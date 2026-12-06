"""Normalize a `datafarm.request/1` YAML into a B `datafarm.task-request/1` YAML.

    python tools/request_to_task.py --request request.yaml --output task-request.yaml \\
        [--facts facts.json] [--meta task-request.meta.json]

`facts.json` is an optional list of already-measured parameters in
`datafarm.task-request/1` form; the normalizer carries them through only when
they reference the derived goal. It never invents a threshold or relation.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import yaml  # noqa: E402

from datafarm.kernel.io import sha256_bytes  # noqa: E402
from datafarm.request.schema import validate_request  # noqa: E402
from datafarm.task.to_task import build_task_request  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tools/request_to_task.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--facts", type=Path)
    parser.add_argument("--meta", type=Path)
    args = parser.parse_args(argv)
    meta_path = args.meta or args.output.with_suffix(".meta.json")
    if meta_path.resolve() == args.output.resolve():
        parser.exit(2, "output and meta must be different files\n")
    if args.output.exists() or meta_path.exists():
        parser.exit(2, "output or meta exists; normalization never overwrites\n")
    try:
        raw = args.request.read_bytes()
        request = validate_request(yaml.safe_load(raw)).model_dump(by_alias=True, exclude_none=True)
        facts = json.loads(args.facts.read_text(encoding="utf-8")) if args.facts else None
        payload, meta = build_task_request(request, source_sha256=sha256_bytes(raw), facts=facts)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        text = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
        meta["task_request_sha256"] = sha256_bytes(text.encode("utf-8"))
        written: list[Path] = []
        try:
            for path, content in ((args.output, text),
                                  (meta_path, json.dumps(meta, indent=1, sort_keys=True) + "\n")):
                with path.open("x", encoding="utf-8") as handle:
                    written.append(path)
                    handle.write(content)
        except OSError:
            for path in written:
                path.unlink(missing_ok=True)
            raise
        print(json.dumps({"task_request": str(args.output), "meta": str(meta_path),
                          "sha256": meta["task_request_sha256"]}, indent=1))
        return 0
    except (ValueError, OSError, yaml.YAMLError) as exc:
        parser.exit(2, f"{type(exc).__name__}: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
