"""Source-bound offline terminal-event replay; no control or physics stepping.

Periodic video remains CFR. Terminal images are separate lossless artifacts, never
an invented video timestamp. A sealed source event is not a capture-complete receipt.
"""
from __future__ import annotations

from io import BytesIO
import subprocess

from datafarm.kernel.io import sha256_json
from datafarm.ir.common import check

EVENT_SCHEMA = "datafarm.terminal-event/1"
CAPTURE_SCHEMA = "datafarm.terminal-capture/1"
MODE = "offline_terminal_event_recorded_state_replay"


def terminal_event(episode):
    states, actions = episode["state_trace"], episode["actions"]
    termination = episode["termination"]
    last = states[-1] if states else None
    complete = bool(termination["trace_complete"] and last is not None
                    and last["control_step"] == len(actions))
    event = {"schema": EVENT_SCHEMA, "episode_id": episode["setup"]["episode_id"],
             "termination_status": termination["status"], "reason_code": termination["reason_code"],
             "expected_control_step": len(actions),
             "last_recorded_control_step": last["control_step"] if last else None,
             "control_step": last["control_step"] if complete else None,
             "time_s": last["time_s"] if complete else None,
             "state_sha256": sha256_json(last) if complete else None,
             "trace_complete": complete,
             "unclosed_action_interval_steps": None if complete else [len(states)-1, len(actions)]}
    return {**event, "event_id": sha256_json(event)}


def source_event(episode, *, allow_legacy=False):
    expected = terminal_event(episode)
    recorded = episode["termination"].get("event")
    if recorded is None:
        check(allow_legacy, "sealed Episode terminal event missing; explicit legacy replay opt-in required")
        return expected, "legacy_derived"
    check(recorded == expected, "terminal event differs from sealed Episode state/termination")
    return recorded, "recorded"


def observation_intervals(steps, terminal_step):
    check(bool(steps) and steps[0] == 0 and steps == sorted(set(steps)), "invalid periodic observation steps")
    check(type(terminal_step) is int and terminal_step >= steps[-1], "terminal precedes periodic observations")
    # Each endpoint is (kind, index), not a fabricated CFR frame index.
    observations = [(s, "periodic", i) for i, s in enumerate(steps)]
    if terminal_step > steps[-1]:
        observations.append((terminal_step, "terminal", 0))
    elif len(observations) > 1:
        observations[-1] = (terminal_step, "terminal", 0)
    return [{"start_step": a[0], "end_step": b[0], "start_kind": a[1], "start_index": a[2],
             "end_kind": b[1], "end_index": b[2]} for a, b in zip(observations, observations[1:])]


def image_bytes(array, modality):
    import numpy as np
    out = BytesIO()
    if modality == "rgb":
        from PIL import Image
        check(array.dtype == np.uint8 and array.ndim == 3 and array.shape[-1] == 3, "invalid terminal RGB")
        Image.fromarray(array).save(out, format="PNG")
        return out.getvalue(), "image/png", "render.terminal-rgb"
    check(array.ndim == 2 and array.dtype.kind == "f" and np.isfinite(array).all()
          and (array >= 0).all(), "invalid depth (finite metric optical distance required)")
    np.save(out, array, allow_pickle=False)
    return out.getvalue(), "application/x-npy", "render.depth"


def capture_view(event, camera_id, variant_id, intrinsics_ref, intrinsics, modalities, render, store):
    """Invoke a fresh render callback, then synchronously persist returned pixels.

    Errors keep their binding and reason. Even coincident periodic/terminal source
    steps call render again; equal pixels are legal, no pixel inequality heuristic.
    """
    row = {"camera_id": camera_id, "variant_id": variant_id, "control_step": event["control_step"],
           "time_s": event["time_s"], "state_sha256": event["state_sha256"],
           "intrinsics": intrinsics_ref, "T_world_camera": None,
           "modalities": list(modalities), "images": {}, "status": "missing",
           "reason": "TERMINAL_STATE_UNAVAILABLE"}
    if not event["trace_complete"]:
        return row
    try:
        pixels, transform = render()
        row["T_world_camera"] = transform
        for modality in modalities:
            array = pixels[modality]
            check(array.shape[:2] == (intrinsics["height"], intrinsics["width"]), "terminal resolution differs")
            data, media, kind = image_bytes(array, modality)
            row["images"][modality] = store.put_bytes(kind, data, media_type=media).to_dict()
        row.update(status="ok", reason="")
    except Exception as exc:
        row.update(status="error", reason=f"{type(exc).__name__}: {exc}")
    return row


def flush_encoder(encoder, timeout_s=120):
    """Wait for CFR encoding to finish before returning bytes or reporting failure."""
    import math
    check(type(timeout_s) in (int, float) and math.isfinite(timeout_s) and timeout_s > 0,
          "encode flush timeout must be finite and positive")
    process = getattr(encoder, "process", None)
    if process is None:  # software test sink; real production Encoder always has a process
        return encoder.close()
    process.stdin.close()
    try:
        code = process.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise RuntimeError("ENCODE_FLUSH_TIMEOUT") from None
    check(code == 0, "ENCODE_FLUSH_FAILED")
    return encoder.path.read_bytes()


def receipt(*, event, origin, episode_ref, scene_ref, spec_ref, views, encode_complete, write_complete):
    complete = (event["trace_complete"] and bool(views) and all(v["status"] == "ok" for v in views)
                and encode_complete and write_complete)
    return {"schema": CAPTURE_SCHEMA, "mode": MODE, "event": event, "event_origin": origin,
            "episode": dict(episode_ref), "scene_graph": dict(scene_ref), "render_spec": dict(spec_ref),
            "views": views, "status": "complete" if complete else "failed",
            "flush": {"encode": "complete" if encode_complete else "failed",
                      "write": "complete" if write_complete else "failed", "pending": 0},
            "reason": "" if complete else "TERMINAL_CAPTURE_INCOMPLETE"}
