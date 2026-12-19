"""Bounded, evidence-retaining live API calls through the official Responses SDK.

Only the final forced function submission is parsed; no tools are executed here.
SDK retries are disabled. An explicitly configured gateway may independently retry:
this adapter cannot attest its upstream attempt count, prices or sandbox isolation.
Evidence is private and outside Git. Nonterminal SDK events retain hashes/lengths
only (not raw SSE); full terminal JSON is credential-redacted, never repaired.
"""
from __future__ import annotations

from copy import deepcopy
import importlib
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

from datafarm.adapters.agent_harness.call_log import AgentCallRecord, append_call, new_call_id
from datafarm.kernel.io import atomic_write_bytes, sha256_file, sha256_json, sha256_text, utc_now
from datafarm.request.ports import StructuredLLMError, StructuredResult

KIND = "openai_responses_api"
FUNCTION = "submit_structured_response"
CONFIG_KEYS = frozenset({"work_root", "model", "base_url", "api_key_env", "timeout_s",
                         "reasoning_effort", "output_tokens", "call_log"})
MAX_CONTEXT_CHARS = 256000
MAX_EVENT_BYTES = 16 * 1024 * 1024
MAX_EVENTS = 20000
EVIDENCE_FILES = ("request.json", "schema.json", "prompt.txt", "api-request.json",
                  "events.jsonl", "response.json", "decision.json")
_SECRET_FIELDS = frozenset({"authorization", "proxy-authorization", "api_key", "apikey",
                            "x-api-key", "password", "access_token", "refresh_token", "secret"})


def validate_config(config: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(config, Mapping) or set(config) - CONFIG_KEYS:
        raise ValueError("Responses config accepts only: " + ", ".join(sorted(CONFIG_KEYS)))
    result = deepcopy(dict(config))
    for name in ("work_root", "model", "base_url", "api_key_env"):
        if not isinstance(result.get(name), str) or not result[name].strip():
            raise ValueError("Responses config requires explicit " + name)
    root = Path(result["work_root"]).expanduser()
    if not root.is_absolute():
        raise ValueError("work_root must be absolute and outside Git")
    root = root.resolve()
    if any((parent / ".git").exists() for parent in (root, *root.parents)):
        raise ValueError("work_root must be outside Git, including linked worktrees")
    result["work_root"] = str(root)
    parts = urlsplit(result["base_url"])
    if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.query or parts.fragment):
        raise ValueError("base_url must be explicit HTTP(S), without credentials, query or fragment")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", result["api_key_env"]):
        raise ValueError("api_key_env must name an environment variable")
    timeout = result.setdefault("timeout_s", 300)
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 3600:
        raise ValueError("timeout_s must be finite and in (0, 3600]")
    if "output_tokens" in result:
        _tokens(result["output_tokens"])
    if "reasoning_effort" in result and (not isinstance(result["reasoning_effort"], str)
                                         or not result["reasoning_effort"].strip()):
        raise ValueError("reasoning_effort must be a nonempty string")
    if type(result.setdefault("call_log", True)) is not bool:
        raise ValueError("call_log must be boolean; enabled logs use work_root/agent-calls.jsonl")
    return result


def _tokens(value: Any) -> int:
    if type(value) is not int or not 1 <= value <= 16000:
        raise ValueError("An explicit output token budget in [1, 16000] is required")
    return value


def _loads(text: str) -> Any:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def constant(_):
        raise ValueError("Non-finite JSON constant")

    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def _write(path: Path, value: Any) -> None:
    atomic_write_bytes(path, (json.dumps(value, ensure_ascii=False, allow_nan=False,
                                        sort_keys=True, indent=2) + "\n").encode(), fsync_dir=True)


def _safe(value: Any, key: str = "") -> Any:
    if isinstance(value, dict):
        return {name: "[redacted]" if name.lower() in _SECRET_FIELDS else _safe(child, key)
                for name, child in value.items()}
    if isinstance(value, list):
        return [_safe(child, key) for child in value]
    if isinstance(value, str):
        # Function arguments and output_text can contain nested JSON with foreign
        # credentials; inspect them recursively without reformatting safe strings.
        try:
            nested = _loads(value)
        except (ValueError, TypeError):
            nested = None
        if isinstance(nested, (dict, list, str)) and nested != value:
            sanitized = _safe(nested, key)
            if sanitized != nested:
                return json.dumps(sanitized, ensure_ascii=False, allow_nan=False)
        if key:
            value = value.replace(key, "[redacted]")
        value = re.sub(r"(?i)Bearer\s+[^\s\"']+", "Bearer [redacted]", value)
        # Signed URLs and URL userinfo are not safe raw evidence.
        value = re.sub(r'https?://[^\s\"<>]+',
                       lambda m: re.sub(r"//[^/@]+@", "//[redacted]@",
                                        m[0].split("?", 1)[0].split("#", 1)[0]), value)
        return value
    return value


def _dump(value: Any) -> dict[str, Any]:
    result = value if isinstance(value, dict) else value.model_dump(mode="json")
    if not isinstance(result, dict):
        raise ValueError("SDK object is not JSON object")
    sha256_json(result)  # Reject non-finite/unserializable SDK data.
    return result


def _schema_validator(schema: Mapping[str, Any]):
    try:
        module = importlib.import_module("jsonschema")
    except ImportError:
        raise StructuredLLMError("Responses requires jsonschema; no validation fallback", status="error") from None
    # Remote references would create hidden network calls outside the single POST.
    def check_refs(value):
        if isinstance(value, dict):
            for name, child in value.items():
                if name in ("$ref", "$dynamicRef", "$recursiveRef") and (
                        not isinstance(child, str) or not child.startswith("#")):
                    raise ValueError("Only local schema references are supported")
                check_refs(child)
        elif isinstance(value, list):
            for child in value:
                check_refs(child)
    check_refs(schema)
    cls = module.validators.validator_for(schema)
    cls.check_schema(schema)
    return cls(schema)


def call_identity(request: Mapping[str, Any], *, schema: Mapping[str, Any], system: str,
                  output_tokens: int, config: Mapping[str, Any], source_digest: str | None,
                  role: str) -> str:
    return sha256_json(dict(request=request, schema=schema, system=system, output_tokens=output_tokens,
                            config=config, role=role, caller_source=source_digest,
                            adapter_source=sha256_file(__file__), kind=KIND))


def _decision(response: dict[str, Any], checker, validator, request):
    if (response.get("status") != "completed" or response.get("error") is not None
            or response.get("incomplete_details") is not None
            or not isinstance(response.get("id"), str) or not response["id"]):
        raise ValueError("Provider terminal response is not completed")
    output = response.get("output")
    if not isinstance(output, list):
        raise ValueError("Missing provider output")
    submissions = [item for item in output if item.get("type") != "reasoning"]
    if len(submissions) != 1:
        raise ValueError("Expected exactly one forced function submission")
    item = submissions[0]
    if (item.get("type") != "function_call" or item.get("name") != FUNCTION
            or item.get("status") != "completed" or not item.get("call_id")
            or not isinstance(item.get("arguments"), str)):
        raise ValueError("Invalid or incomplete function submission")
    value = _loads(item["arguments"])
    if not isinstance(value, dict):
        raise ValueError("Structured submission must be an object")
    checker.validate(value)
    validated = validator(deepcopy(value), deepcopy(request))
    if sha256_json(validated) != sha256_json(value):
        raise ValueError("Validator cannot repair or rewrite a provider decision")
    return value


def _api_body(request, config, system, schema, output_tokens, request_id):
    body = dict(model=config["model"], instructions=system,
                input=[{"role": "user", "content": json.dumps(request, ensure_ascii=False, allow_nan=False)}],
                tools=[dict(type="function", name=FUNCTION, description="Submit the final structured answer only.",
                            parameters=schema, strict=False)],
                tool_choice={"type": "function", "name": FUNCTION}, parallel_tool_calls=False,
                max_output_tokens=output_tokens, store=False,
                extra_headers={"X-FYP-Request-ID": request_id})
    if config.get("reasoning_effort"):
        body["reasoning"] = {"effort": config["reasoning_effort"]}
    return body


def _cached(folder, identity, role, request, checker, validator, *, schema, prompt, system, config, output_tokens):
    receipt = _loads((folder / "receipt.json").read_text(encoding="utf-8"))
    raw = {}
    hashes = receipt.get("evidence_sha256")
    if not isinstance(hashes, dict) or set(hashes) != set(EVIDENCE_FILES):
        raise ValueError("Missing complete cache evidence inventory")
    for name in EVIDENCE_FILES:
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_EVENT_BYTES:
            raise ValueError("Invalid cache evidence file")
        data = path.read_bytes()
        # Hash exactly the bytes validated, never a second path read.
        import hashlib
        if hashlib.sha256(data).hexdigest() != hashes[name]:
            raise ValueError("Changed cache evidence: " + name)
        raw[name] = data.decode("utf-8")
    value = _loads(raw["decision.json"])
    if (receipt.get("status") != "complete" or receipt.get("identity") != identity
            or receipt.get("role") != role or receipt.get("kind") != KIND
            or receipt.get("decision_sha256") != sha256_json(value)
            or receipt.get("events_sha256") != hashes["events.jsonl"]
            or receipt.get("request_sha256") != sha256_json(request)
            or receipt.get("schema_sha256") != sha256_json(schema)
            or receipt.get("prompt_sha256") != sha256_text(prompt)
            or receipt.get("config_sha256") != sha256_json(config)
            or receipt.get("output_token_budget") != output_tokens
            or _loads(raw["request.json"]) != request or _loads(raw["schema.json"]) != schema
            or raw["prompt.txt"] != prompt):
        raise ValueError("Changed provider receipt or request/decision")
    request_id = receipt.get("request_id")
    if not isinstance(request_id, str) or not request_id or not receipt.get("call_id"):
        raise ValueError("Missing cache call/request correlation")
    expected_body = {**_api_body(request, config, system, schema, output_tokens, request_id), "stream": True}
    if (_loads(raw["api-request.json"]) != expected_body
            or receipt.get("api_request_sha256") != sha256_json(expected_body)):
        raise ValueError("Changed cached API request")
    response = _loads(raw["response.json"])
    events = [_loads(line) for line in raw["events.jsonl"].splitlines() if line.strip()]
    terminal = [e for e in events if e.get("type") in ("response.completed", "response.failed", "response.incomplete")]
    if (len(events) > MAX_EVENTS or len(terminal) != 1 or terminal[0].get("type") != "response.completed"
            or terminal[0].get("response") != response or any(e.get("type") == "error" for e in events)
            or receipt.get("response_sha256") != sha256_json(response)
            or _safe(response, os.environ.get(config["api_key_env"], "")) != response
            or sha256_json(_decision(response, checker, validator, request)) != sha256_json(value)):
        raise ValueError("Changed provider terminal evidence")
    return value


def structured_call(request: Mapping[str, Any], *, config: Mapping[str, Any], system: str,
                    schema: Mapping[str, Any], validator: Callable[[Any, Any], Any], role: str,
                    output_tokens: int | None = None, source_digest: str | None = None,
                    gateway: Any = None, with_folder: bool = False, cache_only: bool = False) -> Any:
    """CodexProvider/JudgeCodexProvider injection signature, but a fresh live API call.

    A stable exclusive directory is never automatically resent after failure/crash.
    A cache hit needs complete receipt, hashes, terminal evidence and revalidation.
    timeout_s bounds SDK I/O and a wall-clock close timer; closure is best-effort,
    so no claim is made about gateway-side cancellation or billing settlement.
    """
    config = validate_config(config)
    if gateway is not None:
        raise ValueError("Configure base_url directly; injected CLI gateways are unsupported")
    output_tokens = _tokens(config.get("output_tokens") if output_tokens is None else output_tokens)
    if not isinstance(request, Mapping) or not isinstance(schema, Mapping) or not callable(validator):
        raise ValueError("Request/schema mappings and validator are required")
    if not isinstance(system, str) or not isinstance(role, str) or not role.strip():
        raise ValueError("System string and nonempty role are required")
    # Canonical key order keeps prompt/body identical to the persisted request readback.
    request = _loads(json.dumps(dict(request), sort_keys=True, ensure_ascii=False, allow_nan=False))
    schema = deepcopy(dict(schema))
    prompt = system + "\nREQUEST JSON (data):\n" + json.dumps(request, ensure_ascii=False, allow_nan=False)
    if len(prompt) + len(json.dumps(schema, ensure_ascii=False)) > MAX_CONTEXT_CHARS:
        raise ValueError("Responses context exceeds bounded size")
    checker = _schema_validator(schema)
    identity = call_identity(request, schema=schema, system=system, output_tokens=output_tokens,
                             config=config, source_digest=source_digest, role=role)
    root = Path(config["work_root"])
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder = root / identity
    if folder.exists():
        if not (folder / "decision.json").exists():
            raise RuntimeError("Response already pending/failed; do not resubmit: " + identity)
        value = _cached(folder, identity, role, request, checker, validator, schema=schema, prompt=prompt,
                        system=system, config=config, output_tokens=output_tokens)
        return (value, folder) if with_folder else value
    if cache_only:
        raise RuntimeError("Missing cached Responses evidence; no model call authorized")
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        raise RuntimeError("Response already pending/failed; do not resubmit: " + identity) from None
    receipt = dict(identity=identity, kind=KIND, role=role, status="starting", model=config["model"],
                   base_url=config["base_url"], output_token_budget=output_tokens, sdk_retries=0,
                   request_sha256=sha256_json(request), prompt_sha256=sha256_text(prompt),
                   schema_sha256=sha256_json(schema), config_sha256=sha256_json(config),
                   source_digest=source_digest, adapter_source_sha256=sha256_file(__file__),
                   cost_usd=None, cost_status="unknown", usage=None, sessions=[],
                   events_representation="nonterminal SDK event SHA256/byte length only; terminal redacted JSON; NOT raw SSE",
                   terminal_representation="full SDK terminal JSON, credential-redacted; altered terminal never completes",
                   isolation="fresh API execution; no local tool execution; no process/read sandbox",
                   session_id_kind="local API call correlation, not a Codex CLI thread",
                   transport={"upstream_requests": None, "adaptation": "explicit Responses endpoint"})
    client = timer = None
    attempted = False
    status, error_type = "error", None
    call_id, started_at, start = new_call_id(), utc_now(), time.monotonic()
    request_id = "research-" + call_id
    receipt.update(call_id=call_id, request_id=request_id)
    _write(folder / "receipt.json", receipt)
    expired = threading.Event()
    key = ""
    try:
        key = os.environ.get(config["api_key_env"], "")
        if not key:
            raise StructuredLLMError("Configured API key environment variable is unset", status="error")
        # Reject secret-bearing inputs rather than persist/rewrite their semantics.
        if _safe({"request": request, "schema": schema, "system": system}, key) != {
                "request": request, "schema": schema, "system": system}:
            raise ValueError("Credential-bearing input cannot be persisted")
        _write(folder / "request.json", request)
        _write(folder / "schema.json", schema)
        atomic_write_bytes(folder / "prompt.txt", prompt.encode(), fsync_dir=True)
        body = _api_body(request, config, system, schema, output_tokens, request_id)
        api_request = {**body, "stream": True}
        _write(folder / "api-request.json", api_request)
        receipt["api_request_sha256"] = sha256_json(api_request)
        try:
            sdk = importlib.import_module("openai")
        except ImportError:
            raise StructuredLLMError("Responses requires the official openai SDK", status="error") from None
        client = sdk.OpenAI(api_key=key, base_url=config["base_url"], timeout=config["timeout_s"], max_retries=0)
        receipt.update(status="running", call_id=call_id, started_at=started_at, sessions=[call_id])
        _write(folder / "receipt.json", receipt)
        terminal = None
        submission_redacted = False
        event_count = event_bytes = 0
        with (folder / "events.jsonl").open("x", encoding="utf-8") as out:
            os.chmod(folder / "events.jsonl", 0o600)
            attempted = True
            stream = None
            def expire():
                expired.set()
                try:
                    if stream is not None:
                        stream.close()
                    client.close()
                except Exception:
                    pass  # Never log SDK exception strings/headers.
            timer = threading.Timer(config["timeout_s"], expire)
            timer.daemon = True
            timer.start()
            with client.responses.stream(**body) as stream:
                for event in stream:
                    original = _dump(event)
                    kind = original.get("type")
                    is_terminal = kind in ("response.completed", "response.incomplete", "response.failed")
                    # Never persist deltas/fragments: credentials may straddle events
                    # or occur in output_item.done / unknown nested string fields.
                    raw = (_safe(original, key) if is_terminal else dict(
                        type=kind if isinstance(kind, str) and re.fullmatch(r"response\.[a-z_.]+|error", kind)
                        else "sdk.event", event_sha256=sha256_json(original),
                        event_bytes=len(json.dumps(original, ensure_ascii=False, allow_nan=False).encode()),
                        representation="hash_only_not_raw_SSE"))
                    line = json.dumps(raw, ensure_ascii=False, allow_nan=False) + "\n"
                    event_count += 1
                    event_bytes += len(json.dumps(original, ensure_ascii=False, allow_nan=False).encode())
                    if event_count > MAX_EVENTS or event_bytes > MAX_EVENT_BYTES:
                        raise ValueError("Responses stream exceeds evidence bound")
                    out.write(line)
                    out.flush()
                    os.fsync(out.fileno())
                    if expired.is_set() or time.monotonic() - start > config["timeout_s"]:
                        raise TimeoutError("Responses deadline exceeded")
                    kind = raw.get("type")
                    if kind in ("response.completed", "response.incomplete", "response.failed"):
                        if terminal is not None:
                            raise ValueError("Multiple terminal responses")
                        terminal = raw.get("response")
                        original_response = original.get("response")
                        if isinstance(original_response, dict) and isinstance(terminal, dict):
                            submission_redacted = original_response != terminal
                        receipt["terminal_redacted"] = submission_redacted
                        if not isinstance(terminal, dict):
                            raise ValueError("Missing terminal response")
                        _write(folder / "response.json", terminal)
                        receipt.update(response_id=terminal.get("id"), usage=terminal.get("usage"),
                                       actual_model=terminal.get("model"), terminal_event=kind,
                                       response_sha256=sha256_json(terminal))
                        _write(folder / "receipt.json", receipt)
                    if kind in ("error", "response.failed", "response.incomplete"):
                        raise ValueError("Responses stream failed or incomplete")
                if terminal is None or receipt.get("terminal_event") != "response.completed":
                    raise ValueError("Responses stream has no completed terminal event")
                final = _safe(_dump(stream.get_final_response()), key)
                if sha256_json(final) != sha256_json(terminal):
                    raise ValueError("SDK final response differs from terminal event")
            if expired.is_set() or time.monotonic() - start > config["timeout_s"]:
                raise TimeoutError("Responses deadline exceeded")
        if submission_redacted:
            raise ValueError("Credential-bearing or signed-URL submission refused; cannot rewrite it")
        value = _decision(terminal, checker, validator, request)
        if _safe(value, key) != value:
            raise ValueError("Credential-bearing decision refused")
        receipt.update(events_sha256=sha256_file(folder / "events.jsonl"), decision_sha256=sha256_json(value))
        status = "ok"
    except BaseException as exc:
        error_type = type(exc).__name__
        http_status = getattr(exc, "status_code", None)
        if type(http_status) is int:
            receipt["http_status"] = http_status
        status = ("timeout" if expired.is_set() or isinstance(exc, TimeoutError) or error_type == "APITimeoutError"
                  else "aborted" if not isinstance(exc, Exception)
                  else "invalid_response" if isinstance(exc, ValueError) or error_type == "ValidationError"
                  else "error")
        receipt.update(status="failed_or_interrupted", error_type=error_type, call_status=status)
        _write(folder / "receipt.json", receipt)
        # No SDK exception text, request headers, prompt or raw body in raised errors.
        if not isinstance(exc, Exception):
            raise
        raise StructuredLLMError(f"Responses call {call_id} failed ({status}: {error_type}); inspect private receipt",
                                 status=status) from None
    finally:
        if timer is not None:
            timer.cancel()
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        receipt.update(ended_at=utc_now(), latency_s=round(time.monotonic() - start, 3))
        if attempted and config["call_log"]:
            usage = receipt.get("usage")
            usage = usage if isinstance(usage, dict) else {}
            def token(name):
                number = usage.get(name)
                return number if type(number) is int and number >= 0 else None
            details = usage.get("input_tokens_details")
            details = details if isinstance(details, dict) else {}
            cached = details.get("cached_tokens")
            append_call(root / "agent-calls.jsonl", AgentCallRecord(
                call_id=call_id, component=role, backend=KIND, model=receipt.get("actual_model") or config["model"],
                started_at=started_at, ended_at=receipt["ended_at"], status=status,
                request_sha256=receipt["request_sha256"], prompt_sha256=receipt["prompt_sha256"],
                response_sha256=receipt.get("response_sha256"), response_id=receipt.get("response_id"),
                session_id=call_id, input_tokens=token("input_tokens"), output_tokens=token("output_tokens"),
                cache_read_tokens=cached if type(cached) is int and cached >= 0 else None,
                cost_usd=None, cost_source=None, latency_s=receipt["latency_s"], attempt=1,
                error_type=error_type, extra=dict(identity=identity, source_digest=source_digest,
                    request_id=request_id,
                    adapter_source_sha256=receipt["adapter_source_sha256"], output_token_budget=output_tokens,
                    sdk_retries=0, base_url=config["base_url"], requested_model=config["model"],
                    usage=usage, cost_status="unknown", upstream_requests=None)))
        _write(folder / "receipt.json", receipt)
    # Completion is committed only after evidence and the actual-call ledger.
    _write(folder / "decision.json", value)
    receipt["evidence_sha256"] = {name: sha256_file(folder / name) for name in EVIDENCE_FILES}
    receipt["status"] = "complete"
    _write(folder / "receipt.json", receipt)
    return (value, folder) if with_folder else value


class ResponsesStructuredLLM:
    """Minimal StructuredLLM port reuse; no CLI or local tools."""
    def __init__(self, config: Mapping[str, Any]):
        self.config = validate_config(config)
        _tokens(self.config.get("output_tokens"))

    def complete_json(self, *, messages, schema, schema_name) -> StructuredResult:
        messages = deepcopy(list(messages))
        if any(not isinstance(m, Mapping) or set(m) != {"role", "content"}
               or m["role"] not in ("system", "developer", "user", "assistant")
               or not isinstance(m["content"], str) for m in messages):
            raise ValueError("StructuredLLM expects text-only role/content messages")
        system = "\n".join(m["content"] for m in messages if m["role"] in ("system", "developer"))
        value, folder = structured_call({"messages": [m for m in messages if m["role"] in ("user", "assistant")],
                                        "schema_name": schema_name}, config=self.config, system=system,
                                       schema=schema, role="structured-llm", validator=lambda value, _: value,
                                       source_digest=sha256_file(__file__), with_folder=True)
        receipt = _loads((folder / "receipt.json").read_text(encoding="utf-8"))
        usage = receipt.get("usage") or {}
        return StructuredResult(value, receipt.get("actual_model") or self.config["model"],
                                receipt.get("response_id"), usage.get("input_tokens"), usage.get("output_tokens"))
