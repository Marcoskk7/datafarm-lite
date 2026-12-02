"""One-sentence request drafting through the repository's FYP Responses gateway.

The official `tools/request_draft.py` uses an OpenAI-compatible chat endpoint.
This stage adapter implements the same `StructuredLLM` port with the repo's
`bind_gateway`/`FypGateway` composition, so the server's Codex CLI runs with a
temporary loopback capability and no `codex login`.

    python examples/task/block-stack/request_stage.py --sentence "..." \\
        --config codex-provider.json --out WORK/request.yaml --prompt prompts/request/draft.md
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from datafarm.adapters.agent_harness.codex.structured import structured_call  # noqa: E402
from datafarm.entry.codex_gateway import bind_gateway  # noqa: E402
from datafarm.entry.request_cli import request_yaml, sidecar, sidecar_path  # noqa: E402
from datafarm.request.drafting import draft_request  # noqa: E402
from datafarm.request.ports import StructuredResult  # noqa: E402


class GatewayLLM:
    def __init__(self, config: dict):
        self.config, self.gateway = bind_gateway(config)
        if self.gateway is None:
            raise ValueError("provider config needs a gateway section")
        self.model = self.config.get("model")

    def complete_json(self, *, messages, schema, schema_name):
        system = next(item["content"] for item in messages if item["role"] == "system")
        user = next(item["content"] for item in messages if item["role"] == "user")
        data = structured_call({"sentence": user}, config=self.config, system=system, schema=schema,
                               validator=lambda value, _schema: value, role="request-draft",
                               output_tokens=4000, gateway=self.gateway)
        return StructuredResult(data=data, model=self.model, response_id=None,
                                input_tokens=None, output_tokens=None)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="request_stage.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sentence", required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--prompt", type=Path, default=ROOT / "prompts/request/draft.md")
    args = parser.parse_args(argv)
    side = sidecar_path(args.out)
    if args.out.exists() or side.exists():
        parser.exit(2, "request or sidecar exists; choose a new --out\n")
    instructions = args.prompt.read_text(encoding="utf-8")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    result = draft_request(args.sentence, GatewayLLM(config), instructions=instructions)
    data = request_yaml(result)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    side.write_text(json.dumps(sidecar(result, prompt_file_sha256=hashlib.sha256(
        instructions.encode()).hexdigest(), request_sha256=hashlib.sha256(data).hexdigest()),
        indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"request": str(args.out), "draft": str(side),
                      "request_id": result.request.request_id}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
