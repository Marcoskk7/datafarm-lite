"""CPU-only SDK fakes: no gateway process and no live API traffic."""
from copy import deepcopy
import importlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from datafarm.adapters.llm import responses as r
from datafarm.entry.research_provider import build_judge_provider, build_provider, build_structured_llm
from datafarm.kernel.io import sha256_file, sha256_json
from datafarm.request.ports import StructuredLLMError

SCHEMA = {"type": "object", "additionalProperties": False,
          "properties": {"answer": {"type": "integer", "minimum": 1}}, "required": ["answer"]}


class SDKObject:
    def __init__(self, data):
        self.data = deepcopy(data)

    def model_dump(self, *, mode):
        assert mode == "json"
        return deepcopy(self.data)


def terminal(arguments='{"answer":2}', **changes):
    value = dict(id="resp-test", status="completed", model="arbitrary-resolved-model", error=None,
                 incomplete_details=None, output=[dict(type="function_call", name=r.FUNCTION,
                 call_id="tool-1", status="completed", arguments=arguments)],
                 usage=dict(input_tokens=17, output_tokens=9, total_tokens=26,
                            input_tokens_details={"cached_tokens": 3, "cache_write_tokens": 0},
                            output_tokens_details={"reasoning_tokens": 4}))
    value.update(changes)
    return value


@pytest.fixture
def config(tmp_path):
    return dict(work_root=str(tmp_path / "private"), model="any-provider/model-v42",
                base_url="http://127.0.0.1:18743/v1", api_key_env="RESEARCH_TEST_KEY",
                timeout_s=5, output_tokens=1024, reasoning_effort="whatever-provider-supports")


@pytest.fixture
def sdk(monkeypatch):
    state = SimpleNamespace(calls=[], constructors=[], events=None, final=None, error=None, closed=0)

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

        def __iter__(self):
            if state.error is not None:
                raise state.error
            events = state.events
            if events is None:
                events = [{"type": "response.created", "response": {"id": "resp-test"}},
                          {"type": "response.completed", "response": state.final or terminal()}]
            for event in events:
                if isinstance(event, Exception):
                    raise event
                yield SDKObject(event)

        def get_final_response(self):
            return SDKObject(state.final or terminal())

        def close(self):
            state.closed += 1

    class OpenAI:
        def __init__(self, **kwargs):
            state.constructors.append(kwargs)
            self.responses = SimpleNamespace(stream=self.stream)

        def stream(self, **kwargs):
            state.calls.append(deepcopy(kwargs))
            root = Path(config_root[0])
            folders = list(root.glob("*/receipt.json"))
            receipt = json.loads(folders[-1].read_text())
            assert receipt["status"] == "running"  # persisted BEFORE actual POST
            assert (folders[-1].parent / "api-request.json").exists()
            return Stream()

        def close(self):
            state.closed += 1

    config_root = [None]
    state.root = config_root
    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=OpenAI))
    monkeypatch.setenv("RESEARCH_TEST_KEY", "secret-test-credential-never-persist")
    return state


def call(config, sdk, **kwargs):
    sdk.root[0] = config["work_root"]
    return r.structured_call({"evidence": "measured"}, config=config, system="exact system instruction",
                             schema=SCHEMA, validator=lambda v, _: v, role="research",
                             source_digest="a" * 64, **kwargs)


def records(config):
    return [json.loads(line) for line in (Path(config["work_root"]) / "agent-calls.jsonl").read_text().splitlines()]


def receipt(config):
    return json.loads(next(Path(config["work_root"]).glob("*/receipt.json")).read_text())


def test_success_raw_receipt_tokens_and_no_tools(config, sdk):
    value, folder = call(config, sdk, with_folder=True)
    assert value == {"answer": 2}
    assert {"receipt.json", "events.jsonl", "response.json", "decision.json", "request.json",
            "prompt.txt", "schema.json", "api-request.json"} <= {p.name for p in folder.iterdir()}
    saved = receipt(config)
    assert saved["kind"] == r.KIND and saved["status"] == "complete"
    assert saved["decision_sha256"] == sha256_json(value)
    assert saved["events_sha256"] == sha256_file(folder / "events.jsonl")
    assert saved["sessions"] == [saved["call_id"]]
    assert saved["cost_status"] == "unknown" and saved["cost_usd"] is None
    assert json.loads((folder / "response.json").read_text()) == terminal()
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]
    assert events[-1]["response"] == terminal()
    body = sdk.calls[0]
    assert body["extra_headers"] == {"X-FYP-Request-ID": saved["request_id"]}
    assert saved["call_id"] and saved["request_id"]
    assert body["tools"][0]["parameters"] == SCHEMA
    assert body["tools"][0]["strict"] is False
    assert body["tool_choice"] == {"type": "function", "name": r.FUNCTION}
    assert body["model"] == config["model"] and body["max_output_tokens"] == 1024
    assert body["reasoning"] == {"effort": config["reasoning_effort"]}
    assert body["store"] is False and body["parallel_tool_calls"] is False and "text" not in body
    assert sdk.constructors[0]["max_retries"] == 0
    log = records(config)[0]
    assert (log["input_tokens"], log["output_tokens"], log["cache_read_tokens"]) == (17, 9, 3)
    assert log["response_id"] == "resp-test" and log["model"] == "arbitrary-resolved-model"
    assert log["latency_s"] >= 0 and log["cost_usd"] is None
    assert log["call_id"] == saved["call_id"] and log["extra"]["request_id"] == saved["request_id"]
    assert log["extra"]["sdk_retries"] == 0 and log["extra"]["output_token_budget"] == 1024
    assert log["extra"]["usage"]["output_tokens_details"]["reasoning_tokens"] == 4
    assert "secret-test-credential" not in "".join(p.read_text() for p in folder.iterdir())


def test_cache_without_sdk_or_key(config, sdk, monkeypatch):
    first = call(config, sdk, with_folder=True)
    monkeypatch.delenv("RESEARCH_TEST_KEY")
    monkeypatch.setitem(sys.modules, "openai", None)
    assert call(config, sdk, with_folder=True) == first
    assert len(sdk.calls) == len(records(config)) == 1


@pytest.mark.parametrize("file", ["decision.json", "receipt.json", "response.json", "events.jsonl"])
def test_tampered_cache_is_never_resent(config, sdk, file):
    _, folder = call(config, sdk, with_folder=True)
    (folder / file).write_text('{}')
    with pytest.raises((ValueError, KeyError)):
        call(config, sdk)
    assert len(sdk.calls) == 1


@pytest.mark.parametrize("status", ["starting", "running", "failed_or_interrupted"])
def test_pending_or_failed_folder_never_resent(config, sdk, status):
    normalized = r.validate_config(config)
    identity = r.call_identity({"evidence": "measured"}, schema=SCHEMA, system="exact system instruction",
                              output_tokens=1024, config=normalized, source_digest="a" * 64, role="research")
    folder = Path(config["work_root"]) / identity
    folder.mkdir(parents=True)
    (folder / "receipt.json").write_text(json.dumps({"status": status}))
    with pytest.raises(RuntimeError, match="do not resubmit"):
        call(config, sdk)
    assert not sdk.calls


@pytest.mark.parametrize("argument", ['{', '{}', '{"answer":0}', '{"answer":"2"}',
                                     '{"answer":2,"extra":3}', '[2]', '{"answer":NaN}',
                                     '{"answer":2,"answer":3}', '```json\n{"answer":2}\n```'])
def test_malformed_and_exact_schema_refused(config, sdk, argument):
    sdk.final = terminal(argument)
    with pytest.raises(StructuredLLMError) as error:
        call(config, sdk)
    assert error.value.status == "invalid_response"
    assert receipt(config)["status"] == "failed_or_interrupted"
    assert records(config)[0]["status"] == "invalid_response"
    assert not list(Path(config["work_root"]).glob("*/decision.json"))
    with pytest.raises(RuntimeError):
        call(config, sdk)
    assert len(sdk.calls) == 1


@pytest.mark.parametrize("changes", [{"status": "incomplete"}, {"status": "failed"}, {"status": "in_progress"},
                                     {"error": {"message": "failed"}}, {"incomplete_details": {"reason": "max_output_tokens"}},
                                     {"output": []}, {"id": None}])
def test_noncompleted_terminal_refused(config, sdk, changes):
    sdk.final = terminal(**changes)
    with pytest.raises(StructuredLLMError):
        call(config, sdk)
    assert receipt(config)["status"] == "failed_or_interrupted"
    assert len(records(config)) == 1


@pytest.mark.parametrize("change", [{"name": "execute_shell"}, {"status": "incomplete"},
                                   {"type": "message"}, {"call_id": None}, {"arguments": {"answer": 2}}])
def test_invalid_function_not_executed(config, sdk, change):
    sdk.final = terminal()
    sdk.final["output"][0].update(change)
    with pytest.raises(StructuredLLMError):
        call(config, sdk)
    assert records(config)[0]["status"] == "invalid_response"


def test_multiple_submissions_refused(config, sdk):
    sdk.final = terminal()
    sdk.final["output"] *= 2
    with pytest.raises(StructuredLLMError):
        call(config, sdk)


@pytest.mark.parametrize("events", [[], [{"type": "response.output_item.done", "item": terminal()["output"][0]}],
                                   [{"type": "error", "message": "failure"}],
                                   [{"type": "response.completed"}],
                                   [{"type": "response.incomplete", "response": terminal(status="incomplete")}],
                                   [{"type": "response.failed", "response": terminal(status="failed")}],
                                   [{"type": "response.completed", "response": terminal()}] * 2])
def test_truncated_missing_or_error_terminal(config, sdk, events):
    sdk.events = events
    with pytest.raises(StructuredLLMError):
        call(config, sdk)
    assert len(records(config)) == 1


def test_sdk_terminal_mismatch(config, sdk):
    sdk.events = [{"type": "response.completed", "response": terminal()}]
    sdk.final = terminal('{"answer":3}')
    with pytest.raises(StructuredLLMError):
        call(config, sdk)


@pytest.mark.parametrize("error,status", [(RuntimeError("secret-test-credential-never-persist"), "error"),
                                         (TimeoutError("secret-test-credential-never-persist"), "timeout")])
def test_sdk_errors_safe_logged_once(config, sdk, error, status):
    sdk.error = error
    with pytest.raises(StructuredLLMError) as raised:
        call(config, sdk)
    assert raised.value.status == status and "secret-test-credential" not in str(raised.value)
    log = records(config)[0]
    assert log["status"] == status and log["input_tokens"] is None
    assert "secret-test-credential" not in json.dumps(log) + json.dumps(receipt(config))


def test_error_event_redacted_but_retained(config, sdk):
    sdk.events = [{"type": "error", "authorization": "Bearer other-credential", "message": "secret-test-credential-never-persist",
                   "url": "https://example.test/path?token=private"}]
    with pytest.raises(StructuredLLMError):
        call(config, sdk)
    raw = next(Path(config["work_root"]).glob("*/events.jsonl")).read_text()
    assert "private" not in raw and "other-credential" not in raw and "secret-test-credential" not in raw
    assert "hash_only_not_raw_SSE" in raw and "event_sha256" in raw


def test_missing_jsonschema_explicit_error_no_network(config, sdk, monkeypatch):
    monkeypatch.setitem(sys.modules, "jsonschema", None)
    with pytest.raises(StructuredLLMError, match="jsonschema"):
        call(config, sdk)
    assert not sdk.calls and not Path(config["work_root"]).exists()


def test_missing_sdk_or_key_explicit_error(config, sdk, monkeypatch):
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(StructuredLLMError):
        call(config, sdk)
    assert not sdk.calls and receipt(config)["status"] == "failed_or_interrupted"
    assert not (Path(config["work_root"]) / "agent-calls.jsonl").exists()


def test_no_key_never_imports_sdk(config, sdk, monkeypatch):
    monkeypatch.delenv("RESEARCH_TEST_KEY")
    with pytest.raises(StructuredLLMError):
        call(config, sdk)
    assert not sdk.constructors


@pytest.mark.parametrize("changes", [{"model": ""}, {"base_url": None}, {"api_key": "never"},
                                     {"base_url": "https://user:pass@example.test/v1"},
                                     {"base_url": "http://example.test/v1?key=no"}, {"api_key_env": "bad-name"},
                                     {"timeout_s": 0}, {"timeout_s": float("nan")}, {"output_tokens": True},
                                     {"output_tokens": 16001}, {"call_log": "false"}, {"provider": "claude"},
                                     {"work_root": "relative"}])
def test_bad_config_no_sdk(config, sdk, changes):
    config.update(changes)
    with pytest.raises(ValueError):
        call(config, sdk)
    assert not sdk.constructors


def test_root_cannot_be_in_git(config, tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    (root / ".git").write_text("gitdir: elsewhere")
    config["work_root"] = str(root / "raw")
    with pytest.raises(ValueError, match="outside Git"):
        r.validate_config(config)


def test_explicit_budget_and_log_opt_out(config, sdk):
    config.pop("output_tokens")
    with pytest.raises(ValueError, match="explicit output"):
        call(config, sdk)
    config["call_log"] = False
    assert call(config, sdk, output_tokens=7) == {"answer": 2}
    assert sdk.calls[0]["max_output_tokens"] == 7
    assert not (Path(config["work_root"]) / "agent-calls.jsonl").exists()


def test_identity_binds_all_inputs(config):
    args = dict(request={"a": 1}, schema=SCHEMA, system="s", output_tokens=10,
                config=r.validate_config(config), source_digest="a" * 64, role="r")
    identity = r.call_identity(**args)
    for key, value in dict(request={"a": 2}, schema={}, system="t", output_tokens=11,
                           config={**args["config"], "model": "new-model"}, source_digest="b" * 64, role="r2").items():
        assert r.call_identity(**{**args, key: value}) != identity


def test_cache_revalidates_and_cannot_repair(config, sdk):
    _, folder = call(config, sdk, with_folder=True)
    with pytest.raises(ValueError, match="repair"):
        r.structured_call({"evidence": "measured"}, config=config, system="exact system instruction",
                          schema=SCHEMA, validator=lambda v, _: {"answer": 3}, role="research", source_digest="a" * 64)
    assert len(sdk.calls) == 1
    assert json.loads((folder / "decision.json").read_text()) == {"answer": 2}


def test_remote_schema_ref_no_call(config, sdk):
    with pytest.raises(ValueError, match="local schema"):
        r.structured_call({}, config=config, system="", schema={"$ref": "https://example.test/schema"},
                          validator=lambda v, _: v, role="r")
    assert not sdk.constructors


def test_stream_bound_no_completion(config, sdk, monkeypatch):
    monkeypatch.setattr(r, "MAX_EVENTS", 1)
    with pytest.raises(StructuredLLMError):
        call(config, sdk)
    assert records(config)[0]["status"] == "invalid_response"


def test_credential_input_refused(config, sdk):
    with pytest.raises(StructuredLLMError):
        r.structured_call({"api_key": "private"}, config=config, system="", schema=SCHEMA,
                          validator=lambda v, _: v, role="r")
    assert not sdk.calls
    assert not list(Path(config["work_root"]).glob("*/request.json"))


def test_entry_builders_and_port(config, sdk):
    cap = build_provider(config)
    judge = build_judge_provider(config)
    assert cap.kind == judge.kind == r.KIND != "codex_cli"
    assert cap.call is judge.call is r.structured_call and len(judge.fingerprint) == 64
    assert not sdk.constructors  # lazy SDK until actual call
    sdk.root[0] = config["work_root"]
    port = build_structured_llm(config)
    result = port.complete_json(messages=[{"role": "system", "content": "schema only"},
                                         {"role": "user", "content": "input evidence"}],
                                schema=SCHEMA, schema_name="request")
    assert result.data == {"answer": 2} and result.input_tokens == 17
    assert result.response_id == "resp-test" and result.model == "arbitrary-resolved-model"
    assert sdk.calls[0]["instructions"] == "schema only"


def test_judge_injected_call_layout_and_budget(config, sdk):
    from datafarm.judge.provider import response_schema
    sdk.root[0] = config["work_root"]
    answer = {"source": "def evaluate(a,b,c): return {}", "conditions": [], "thresholds": [],
              "required_capabilities": [], "missing_inputs": []}
    sdk.final = terminal(json.dumps(answer))
    provider = build_judge_provider(config)
    value, execution = provider.complete("judge_author", {"inputs": {}})
    assert value == answer and execution["kind"] == r.KIND
    assert execution["receipt"]["decision_sha256"] == sha256_json(answer)
    assert len(execution["events_sha256"]) == 64
    assert sdk.calls[0]["max_output_tokens"] == 8000
    assert sdk.calls[0]["tools"][0]["parameters"] == response_schema("judge_author")


def test_import_lazy_without_sdk(monkeypatch):
    monkeypatch.setitem(sys.modules, "openai", None)
    assert importlib.reload(r).KIND == "openai_responses_api"



def test_secret_in_terminal_submission_never_promoted(config, sdk):
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
    sdk.root[0] = config["work_root"]
    sdk.final = terminal('{"answer":"secret-test-credential-never-persist"}')
    with pytest.raises(StructuredLLMError):
        r.structured_call({}, config=config, system="", schema=schema, role="secret-test",
                          validator=lambda v, _: v)
    assert receipt(config)["status"] == "failed_or_interrupted"
    folder = next(Path(config["work_root"]).glob("*/receipt.json")).parent
    assert not (folder / "decision.json").exists()
    assert "secret-test-credential" not in "".join(p.read_text() for p in folder.iterdir())


def test_usage_missing_is_unknown(config, sdk):
    sdk.final = terminal(usage=None)
    call(config, sdk)
    assert records(config)[0]["input_tokens"] is None
    assert records(config)[0]["output_tokens"] is None


def test_wall_clock_timeout_closes_and_refuses(config, sdk, monkeypatch):
    class ExpiredTimer:
        def __init__(self, _, callback):
            self.callback = callback

        def start(self):
            self.callback()

        def cancel(self):
            pass

    monkeypatch.setattr(r.threading, "Timer", ExpiredTimer)
    with pytest.raises(StructuredLLMError) as error:
        call(config, sdk)
    assert error.value.status == "timeout" and sdk.closed
    assert receipt(config)["status"] == "failed_or_interrupted"


def test_official_sdk_stream_over_mock_http_only(config, monkeypatch):
    """Real SDK SSE/event accumulator; MockTransport cannot open a socket."""
    import httpx
    import openai
    from openai.types.responses import Response

    config["timeout_s"] = 120
    key = "sdk-offline-key-not-for-network"
    monkeypatch.setenv("RESEARCH_TEST_KEY", key)
    result = Response.model_validate({**terminal(), "created_at": 1, "object": "response",
                                     "parallel_tool_calls": False, "tool_choice": {"type": "function", "name": r.FUNCTION},
                                     "tools": []}).model_dump(mode="json")
    events = [{"type": "response.created", "sequence_number": 0,
               "response": {**result, "status": "in_progress", "output": []}},
              {"type": "response.completed", "sequence_number": 1, "response": result}]
    requests = []

    def handle(request):
        requests.append(request)
        # Assert after SDK return so assertion failures are not wrapped as network errors.
        sse = "".join("event: " + event["type"] + "\ndata: " + json.dumps(event) + "\n\n" for event in events)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    real_client = openai.OpenAI
    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: real_client(
        **kwargs, http_client=httpx.Client(transport=httpx.MockTransport(handle))))
    value, folder = r.structured_call({}, config=config, system="offline", schema=SCHEMA, role="sdk-offline",
                                      validator=lambda v, _: v, with_folder=True)
    assert value == {"answer": 2} and len(requests) == 1
    assert requests[0].url.path == "/v1/responses" and requests[0].method == "POST"
    assert json.loads(requests[0].content)["stream"] is True
    assert requests[0].headers["X-FYP-Request-ID"].startswith("research-call-")
    saved = json.loads((folder / "receipt.json").read_text())
    assert saved["status"] == "complete" and saved["response_id"] == "resp-test"
    assert key not in "".join(p.read_text() for p in folder.iterdir())


@pytest.mark.parametrize("name", ["request.json", "schema.json", "prompt.txt", "api-request.json"])
def test_cache_all_request_artifacts_guarded(config, sdk, name):
    _, folder = call(config, sdk, with_folder=True)
    (folder / name).write_text("changed invalid evidence")
    with pytest.raises(ValueError, match="Changed cache evidence"):
        call(config, sdk)
    assert len(sdk.calls) == 1


@pytest.mark.parametrize("name", ["request.json", "schema.json", "prompt.txt", "api-request.json"])
def test_cache_rehashed_request_artifacts_still_match_current_input(config, sdk, name):
    _, folder = call(config, sdk, with_folder=True)
    (folder / name).write_text('{}' if name != "prompt.txt" else "different prompt")
    saved = json.loads((folder / "receipt.json").read_text())
    saved["evidence_sha256"][name] = sha256_file(folder / name)
    (folder / "receipt.json").write_text(json.dumps(saved))
    with pytest.raises(ValueError):
        call(config, sdk)
    assert len(sdk.calls) == 1


def test_split_key_deltas_hash_only_no_fragment_leak(config, sdk):
    key = "secret-test-credential-never-persist"
    sdk.events = [{"type": "response.function_call_arguments.delta", "delta": key[:14]},
                  {"type": "response.function_call_arguments.delta", "delta": key[14:]},
                  {"type": "response.output_item.done", "item": {"arguments": key}},
                  {"type": "response.completed", "response": terminal()}]
    _, folder = call(config, sdk, with_folder=True)
    raw = (folder / "events.jsonl").read_text()
    assert key not in raw and key[:14] not in raw and key[14:] not in raw
    events = [json.loads(line) for line in raw.splitlines()]
    assert all("delta" not in e and "item" not in e for e in events[:-1])
    assert all(e["representation"] == "hash_only_not_raw_SSE" for e in events[:-1])
    assert events[-1]["response"] == terminal()
    saved = receipt(config)
    assert "NOT raw SSE" in saved["events_representation"]
    assert saved["terminal_redacted"] is False


@pytest.mark.parametrize("envelope", [
    {"api_key": "foreign-provider-secret"},
    {"wrapper": json.dumps({"api_key": "foreign-provider-secret"})},
    {"wrapper": json.dumps({"deep": json.dumps({"authorization": "Bearer foreign-provider-secret"})})},
])
def test_nested_string_json_credentials_refused_not_repaired(config, sdk, envelope):
    schema = {"type": "object", "additionalProperties": True}
    sdk.root[0] = config["work_root"]
    sdk.final = terminal(json.dumps(envelope))
    with pytest.raises(StructuredLLMError) as error:
        r.structured_call({}, config=config, system="", schema=schema, role="nested-secret",
                          validator=lambda v, _: v)
    assert error.value.status == "invalid_response"
    folder = next(Path(config["work_root"]).glob("*/receipt.json")).parent
    assert not (folder / "decision.json").exists()
    assert "foreign-provider-secret" not in "".join(p.read_text() for p in folder.iterdir())
    assert receipt(config)["terminal_redacted"] is True
    assert records(config)[0]["status"] == "invalid_response"


def test_safe_json_string_byte_semantics_preserved(config, sdk):
    text = '  { "answer" : 2 }  '
    sdk.final = terminal(text)
    value, folder = call(config, sdk, with_folder=True)
    assert value == {"answer": 2}
    assert json.loads((folder / "response.json").read_text())["output"][0]["arguments"] == text
    assert call(config, sdk) == value and len(sdk.calls) == 1


def test_nested_secret_nonterminal_without_terminal_no_leak(config, sdk):
    sdk.events = [{"type": "response.output_item.done",
                   "item": {"arguments": json.dumps({"api_key": "foreign-provider-secret"})}}]
    with pytest.raises(StructuredLLMError):
        call(config, sdk)
    raw = next(Path(config["work_root"]).glob("*/events.jsonl")).read_text()
    assert "foreign-provider-secret" not in raw and "hash_only_not_raw_SSE" in raw


def test_terminal_foreign_credential_outside_arguments_is_rejected(config, sdk):
    sdk.final = terminal(debug_blob=json.dumps({"api_key": "foreign-provider-secret"}))
    with pytest.raises(StructuredLLMError):
        call(config, sdk)
    folder = next(Path(config["work_root"]).glob("*/receipt.json")).parent
    assert not (folder / "decision.json").exists()
    assert "foreign-provider-secret" not in "".join(p.read_text() for p in folder.iterdir())
