"""One-sentence request drafting through the lab30 Responses relay.

The official `tools/request_draft.py` uses an OpenAI-compatible chat endpoint.
The deployment's usable endpoint is the loopback Responses relay, so this stage
adapter implements the same `StructuredLLM` port with the relay gateway and
reuses `draft_request`, its defaults and its provenance sidecar.

    python examples/task/block-stack/request_stage.py --sentence "..." \\
        --config codex-provider.json --out WORK/request.yaml --prompt prompts/request/draft.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from datafarm.adapters.agent_harness.codex.structured import structured_call  # noqa: E402
from datafarm.entry.request_cli import request_yaml, sidecar, sidecar_path  # noqa: E402
from datafarm.request.drafting import draft_request  # noqa: E402
from datafarm.request.ports import StructuredResult  # noqa: E402
from relay_gateway import Gateway  # noqa: E402


class RelayLLM:
    def __init__(self, config: dict):
        self.config = config
        self.model = config.get("model")

    def complete_json(self, *, messages, schema, schema_name):
        system = next(item["content"] for item in messages if item["role"] == "system")
        user = next(item["content"] for item in messages if item["role"] == "user")
        data = structured_call({"sentence": user}, config=self.config, system=system, schema=schema,
                               validator=lambda value, _schema: value, role="request-draft",
                               output_tokens=4000, gateway=Gateway())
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
    result = draft_request(args.sentence, RelayLLM(config), instructions=instructions)
    data = request_yaml(result)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    side.write_text(json.dumps(sidecar(result, prompt_file_sha256=__import__("hashlib").sha256(
        instructions.encode()).hexdigest(), request_sha256=__import__("hashlib").sha256(data).hexdigest()),
        indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"request": str(args.out), "draft": str(side),
                      "request_id": result.request.request_id}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
