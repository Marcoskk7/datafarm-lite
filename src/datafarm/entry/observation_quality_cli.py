"""Fresh independent observation receipts from sealed ArtifactStore inputs.

Exit 0: eligible; 2: fail/abstain/not_applicable; 1: usage/output error.
This entry never overwrites receipts, mutates Episodes or exports segmentation.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from datafarm.kernel.io import sha256_file, sha256_json
from datafarm.kernel.store import ArtifactStore
from datafarm.task.observation_quality import evaluate_observation_quality


def _read_ref(path: Path, key: str) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    return value.get(key, value) if isinstance(value, dict) else value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("store", "episode-ref", "quality-spec-ref", "capture-ref", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise FileExistsError("receipts never overwrite; select a fresh output")
        receipt = evaluate_observation_quality(ArtifactStore(args.store),
                    _read_ref(args.episode_ref, "episode_ref"),
                    _read_ref(args.quality_spec_ref, "quality_spec_ref"),
                    _read_ref(args.capture_ref, "capture_ref"))
        receipt.pop("receipt_sha256", None)
        receipt["source_code_hashes"]["datafarm.entry.observation_quality_cli"] = sha256_file(__file__)
        wrapper = Path(__file__).resolve().parents[3] / "tools" / "observation_quality.py"
        if wrapper.is_file():
            receipt["source_code_hashes"]["tools.observation_quality"] = sha256_file(wrapper)
        receipt["receipt_sha256"] = sha256_json(receipt)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation protects against concurrent receipt writers.
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        print(json.dumps({"status": receipt["status"], "reason_codes": receipt["reason_codes"],
                          "receipt_sha256": receipt["receipt_sha256"]}))
        return 0 if receipt["status"] == "pass" else 2
    except (OSError, ValueError, TypeError) as exc:
        print(f"{type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
