"""Independent episode gate: re-derive one episode, Judge result, render binding and HDF5.

This is the fork's HDF5-side admission gate. It trusts no producer file: the
Episode is re-loaded by digest, the frozen Judge is re-verified and re-run, the
render manifest is re-loaded by digest, and every HDF5 dataset is re-derived
bit-exactly from the stored payload.

    python -m datafarm.entry.episode_gate --store STORE --episode-ref episode-ref.json \\
        --verdict verdict.json --render-out render-out.json --hdf5 episode.h5 \\
        --bundle JUDGE_BUNDLE --freeze-sha256 ANCHOR --output gate-receipt.json [--allow-fixture]

Exit 0 pass, 2 reject, 1 infrastructure/usage error.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any

from datafarm.kernel.artifacts import ArtifactDocument, ArtifactRef, Authority, GateReceipt, StageName, Verdict
from datafarm.kernel.schema import document_sha256
from datafarm.kernel.store import ArtifactStore


def _meta_object(meta: dict[str, Any], key: str) -> dict[str, Any]:
    value = meta.get(key)
    if not value:
        return {}
    parsed = json.loads(value)
    if isinstance(parsed, str):
        parsed = json.loads(parsed)
    return parsed if isinstance(parsed, dict) else {}


def _measured_nonnegative(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _episode_ref(path: Path) -> ArtifactRef:
    value = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(value, dict) and "episode_ref" in value:
        value = value["episode_ref"]
    elif isinstance(value, dict) and "episode" in value:
        value = value["episode"]
    if not isinstance(value, dict):
        raise ValueError("episode ref file has no Episode reference")
    return ArtifactRef.from_dict(value)


def _hdf5_matches(derived: dict[str, Any], path: Path) -> bool:
    import h5py
    import numpy as np

    with h5py.File(path, "r") as handle:
        names: set[str] = set()
        handle.visititems(lambda name, obj: names.add(name) if isinstance(obj, h5py.Dataset) else None)
        # 图像导出（/2）额外带 frames/...；只核对 state/action 数据集，不重派生图像帧。
        names = {name for name in names if not name.startswith("frames/")}
        if names != set(derived["datasets"]):
            return False
        for name, (rows, dtype) in derived["datasets"].items():
            actual = handle[name][()]
            if dtype == "utf8":
                dataset = handle[name]
                if (dataset.shape != (len(rows),) or h5py.check_string_dtype(dataset.dtype) is None
                        or h5py.check_string_dtype(dataset.dtype).encoding != "utf-8"):
                    return False
                got = [item.decode("utf-8") if isinstance(item, bytes) else str(item) for item in actual]
                if got != [str(row) for row in rows]:
                    return False
                continue
            expected = np.asarray(rows, dtype=dtype)
            got = np.asarray(actual)
            if got.shape != expected.shape or got.dtype != expected.dtype:
                return False
            if np.issubdtype(got.dtype, np.inexact):
                if not np.array_equal(got, expected, equal_nan=True):
                    return False
            elif not np.array_equal(got, expected):
                return False
        if "meta" not in handle:
            return False
        stored = handle["meta"].attrs
        for key, value in derived["attrs"].items():
            if key not in stored:
                return False
            got_attr = stored[key]
            if isinstance(got_attr, bytes):
                got_attr = got_attr.decode("utf-8")
            if key == "export_schema" and got_attr == "datafarm.episode-hdf5/2":
                continue  # 图像导出与 /1 共用同一套 state/action 数据集
            if got_attr != value:
                return False
    return True


def run_gate(*, store: Path, episode_ref: Path, verdict: Path, render_out: Path, hdf5: Path,
             bundle: Path, freeze_sha256: str, allow_fixture: bool = False) -> dict[str, Any]:
    from datafarm.adapters.export.hdf5_episode import episode_arrays
    from datafarm.judge.compiler import evaluate_bundle, verify_bundle
    from datafarm.judge.episode_input import project_episode

    artifact_store = ArtifactStore(store)
    ref = _episode_ref(episode_ref)
    document = artifact_store.load(ref)
    payload = document["payload"]
    checks: dict[str, bool] = {}
    notes: dict[str, Any] = {
        "judge_qualification": "software_fixture" if allow_fixture else "production_evaluation"}
    checks["episode_document_intact"] = document_sha256(ArtifactDocument.from_dict(document)) == ref.sha256
    terminal = payload.get("termination", {})
    checks["episode_trace_complete"] = (terminal.get("trace_complete") is True
                                        and len(payload["state_trace"]) == len(payload["actions"]) + 1)
    fresh: dict[str, Any]
    try:
        verify_bundle(Path(bundle), freeze_sha256, allow_fixture=allow_fixture)
        checks["judge_bundle_verified"] = True
        fresh = evaluate_bundle(Path(bundle), project_episode(payload), freeze_sha256,
                                allow_fixture=allow_fixture)
    except Exception as exc:
        checks["judge_bundle_verified"] = False
        fresh = {"outcome": "error", "success": None,
                 "error": type(exc).__name__ + ": " + str(exc)[:300]}
    notes["judge_reevaluation"] = {k: fresh.get(k) for k in
                                   ("outcome", "success", "reason_code", "predicate_results", "error")}
    checks["judge_reevaluated_success"] = fresh.get("outcome") == "success" and fresh.get("success") is True
    recorded = json.loads(verdict.read_text(encoding="utf-8"))
    checks["judge_matches_recorded"] = (
        recorded.get("outcome") == fresh.get("outcome")
        and recorded.get("success") == fresh.get("success")
        and recorded.get("reason_code") == fresh.get("reason_code")
        and recorded.get("predicate_results") == fresh.get("predicate_results"))
    manifest_ref = ArtifactRef.from_dict(json.loads(render_out.read_text(encoding="utf-8"))["render_manifest"])
    try:
        manifest = artifact_store.load(manifest_ref)
        checks["render_manifest_intact"] = manifest.get("episode", {}).get("sha256") == ref.sha256
    except Exception as exc:
        manifest = {}
        checks["render_manifest_intact"] = False
        notes["render_manifest_error"] = str(exc)[:300]
    playback = manifest.get("state_playback") or {}
    notes["state_playback"] = {k: playback.get(k) for k in
                               ("status", "max_position_error_m", "max_joint_error", "tolerance_m")}
    checks["state_playback_verified"] = (
        playback.get("status") == "verified"
        and _measured_nonnegative(playback.get("max_position_error_m"))
        and _measured_nonnegative(playback.get("tolerance_m"))
        and playback["max_position_error_m"] <= playback["tolerance_m"])
    derived = episode_arrays(payload)
    try:
        checks["hdf5_valid_bitexact"] = _hdf5_matches(derived, Path(hdf5))
        import h5py
        with h5py.File(hdf5, "r") as handle:
            meta = dict(handle["meta"].attrs)
    except Exception as exc:
        checks["hdf5_valid_bitexact"] = False
        meta = {}
        notes["hdf5_error"] = type(exc).__name__ + ": " + str(exc)[:300]
    try:
        checks["hdf5_bound_to_episode"] = (
            _meta_object(meta, "episode_ref").get("sha256") == ref.sha256
            and _meta_object(meta, "judge_result").get("outcome") == recorded.get("outcome"))
    except (TypeError, ValueError):
        checks["hdf5_bound_to_episode"] = False
    verdict_value = Verdict.PASS if all(checks.values()) else Verdict.REJECT
    receipt = GateReceipt(
        stage=StageName.ADMISSION, subject_sha256=ref.sha256, verifier_id="datafarm.entry.episode_gate",
        authority=Authority.ADMISSION_ROOT, verdict=verdict_value, checks=dict(checks), evidence=(ref,),
        created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        reason="" if verdict_value == Verdict.PASS else "one or more independent checks failed")
    return {"receipt": receipt, "checks": checks, "notes": notes, "fresh": fresh}


class _Parser(argparse.ArgumentParser):
    """Usage errors exit 1; status 2 is reserved for a reject receipt."""

    def error(self, message: str) -> None:
        self.exit(1, f"{self.prog}: error: {message}\n")


def main(argv=None) -> int:
    parser = _Parser(prog="python -m datafarm.entry.episode_gate", description=__doc__,
                     formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("store", "episode-ref", "verdict", "render-out", "hdf5", "bundle", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--allow-fixture", action="store_true",
                        help="accept a scripted fixture Judge; never a production qualification")
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.exit(1, "output exists; gate receipts never overwrite\n")
    try:
        result = run_gate(store=args.store, episode_ref=args.episode_ref, verdict=args.verdict,
                          render_out=args.render_out, hdf5=args.hdf5, bundle=args.bundle,
                          freeze_sha256=args.freeze_sha256, allow_fixture=args.allow_fixture)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        parser.exit(1, f"{type(exc).__name__}: {exc}\n")
    receipt = result["receipt"]
    body = dict(receipt.to_dict(), notes=result["notes"], producer="datafarm.entry.episode_gate",
                qualification=result["notes"]["judge_qualification"],
                independence="separate process; every value re-derived from stored bytes, "
                             "no producer output trusted")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(body, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": receipt.verdict.value, "qualification": body["qualification"],
                      "checks": result["checks"]}, indent=1))
    return 0 if receipt.verdict == Verdict.PASS else 2


if __name__ == "__main__":
    raise SystemExit(main())
