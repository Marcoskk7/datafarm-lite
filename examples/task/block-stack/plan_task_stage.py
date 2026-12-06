"""Task-plan stage for the block-stack example.

env: SCENE_PREP (accepted prepared dir with check.json + store), TASK_DIR
(work dir with task-request.yaml and capabilities.json),
CODEX_PROVIDER_CONFIG (provider JSON with a `gateway` section; default:
TASK_DIR/../codex-provider.json).
"""
from __future__ import annotations

import functools
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from datafarm.adapters.agent_harness.codex import structured  # noqa: E402
from datafarm.entry.codex_gateway import bind_gateway  # noqa: E402
from datafarm.entry.task_plan import plan_request  # noqa: E402
from datafarm.kernel.artifacts import ArtifactRef  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402


def main() -> int:
    prep = Path(os.environ["SCENE_PREP"])
    work = Path(os.environ["TASK_DIR"])
    store = ArtifactStore(prep / "store")
    scene_ref = json.loads((prep / "check.json").read_text(encoding="utf-8"))["scene_graph"]
    capability = json.loads((work / "capabilities.json").read_text(encoding="utf-8"))
    provider_path = Path(os.environ.get("CODEX_PROVIDER_CONFIG", work.parent / "codex-provider.json"))
    provider, gateway = bind_gateway(json.loads(provider_path.read_text(encoding="utf-8")))
    if gateway is None:
        raise SystemExit("provider config needs a gateway section")
    # The Codex CLI is a Node script with `#!/usr/bin/env node`; put its own bin dir on PATH.
    os.environ["PATH"] = str(Path(provider["executable"]).parent) + ":" + os.environ.get("PATH", "")
    call = functools.partial(structured.structured_call, gateway=gateway)
    result = plan_request(request_yaml=work / "task-request.yaml", scene_refs=[scene_ref],
                          capabilities=[capability], scene_group_id="group.stack-nvidia-cube",
                          store=store, out_dir=work / os.environ.get("PLAN_OUT", "plan"),
                          provider_config=provider, approve_model=True, call=call)
    (work / "plan-result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    table = store.load(ArtifactRef.from_dict(result["table_ref"]))
    (work / "task-table.json").write_text(json.dumps(table, indent=1), encoding="utf-8")
    for index, ref in enumerate(result["public_task_refs"]):
        (work / f"public-task-{index}.json").write_text(
            json.dumps(store.load(ArtifactRef.from_dict(ref)), indent=1), encoding="utf-8")
    print(json.dumps([{k: task.get(k) for k in ("task_id", "status", "missing_capabilities", "episode_count")}
                      for task in table["tasks"]], indent=1))
    print("unresolved", table["unresolved"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
