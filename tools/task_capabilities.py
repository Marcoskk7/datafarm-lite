"""Build a `datafarm.task-capabilities/1` record from one accepted SceneGraph.

    python tools/task_capabilities.py --store STORE --scene-ref scene-ref.json \\
        --motion motion.json --budgets budgets.json --output capabilities.json \\
        [--gripper-joint NAME] [--overrides overrides.json] [--extra-observations extra.json]

`motion` and `budgets` are explicit host facts. Observations are derived from the
SceneGraph and AssetRecords; an override needs a stated basis.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from datafarm.kernel.artifacts import ArtifactRef  # noqa: E402
from datafarm.kernel.io import sha256_file  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402
from datafarm.task.capabilities import build_capabilities  # noqa: E402


def _load(path: Path | None, default):
    return json.loads(path.read_text(encoding="utf-8")) if path else default


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tools/task_capabilities.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--scene-ref", type=Path, required=True)
    parser.add_argument("--motion", type=Path, required=True)
    parser.add_argument("--budgets", type=Path, required=True)
    parser.add_argument("--gripper-joint")
    parser.add_argument("--overrides", type=Path)
    parser.add_argument("--extra-observations", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.exit(2, "output exists; capability builds never overwrite\n")
    try:
        scene_ref = json.loads(args.scene_ref.read_text(encoding="utf-8"))
        ArtifactRef.from_dict(scene_ref)
        value = build_capabilities(
            ArtifactStore(args.store), scene_ref,
            motion=_load(args.motion, {}), budgets=_load(args.budgets, {}),
            gripper_joint=args.gripper_joint,
            overrides=_load(args.overrides, None),
            extra_observations=_load(args.extra_observations, None),
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        created = False
        try:
            with args.output.open("x", encoding="utf-8") as handle:
                created = True
                handle.write(text)
        except OSError:
            if created:
                args.output.unlink(missing_ok=True)
            raise
        print(json.dumps({"capabilities": str(args.output), "sha256": sha256_file(args.output)}, indent=1))
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"{type(exc).__name__}: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
