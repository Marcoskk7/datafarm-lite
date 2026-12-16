"""Explicit, non-destructive RGB crop/resize/pad with calibration and frame provenance.

No camera-role heuristics, simulator dependency, default model resolution, temporal
interpolation, or dataset admission. Integer half-open crop bounds precede resize
and padding. Pixel centers follow Pillow's half-pixel resize convention.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from PIL import Image, ImageOps

TRANSFORM_VERSION = "datafarm.image-transform/1"
INTERPOLATIONS = {name.lower(): value for name, value in Image.Resampling.__members__.items()}


def _integer(value, where: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{where} must be an integer >= {minimum}")
    return value


def _tuple(value, size: int, where: str, minimum: int = 0) -> tuple[int, ...]:
    if not isinstance(value, (list, tuple)) or len(value) != size:
        raise ValueError(f"{where} must have {size} integer values")
    return tuple(_integer(v, where, minimum) for v in value)


def validate_intrinsics(K) -> list[list[float]]:
    """Copy a finite 3x3 pinhole K; preserve skew and off-axis principal points."""
    try:
        rows = [list(row) for row in K]
        if len(rows) != 3 or any(len(row) != 3 for row in rows):
            raise ValueError
        if any(isinstance(v, (bool, str, bytes)) for row in rows for v in row):
            raise ValueError
        rows = [[float(v) for v in row] for row in rows]
        if (not all(math.isfinite(v) for row in rows for v in row)
                or rows[0][0] <= 0 or rows[1][1] <= 0 or rows[2] != [0.0, 0.0, 1.0]):
            raise ValueError
        return rows
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("intrinsics must be a finite 3x3 pinhole K with positive fx/fy and bottom [0,0,1]") from exc


def _mapping(value: dict) -> dict:
    if not isinstance(value, dict):
        raise ValueError("frame_mapping must be an object")
    for key in ("frame_index", "control_step", "state_index"):
        _integer(value.get(key), f"frame_mapping.{key}")
    if "action_index" not in value:
        raise ValueError("frame_mapping.action_index is required")
    if value["action_index"] is None:
        if value.get("action_status") != "terminal_observation":
            raise ValueError("null action_index requires action_status=terminal_observation")
    else:
        _integer(value["action_index"], "frame_mapping.action_index")
    if "timestamp_s" in value:
        t = value["timestamp_s"]
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t < 0:
            raise ValueError("frame_mapping.timestamp_s must be finite and nonnegative")
    try:
        return json.loads(json.dumps(value, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise ValueError("frame_mapping must be finite JSON") from exc


def _hash(value: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("original_sha256 must be a lowercase SHA256 hex digest")
    return value


def _geometry(width, height, crop, resize, pad):
    width = _integer(width, "width", 1)
    height = _integer(height, "height", 1)
    box = (0, 0, width, height) if crop is None else _tuple(crop, 4, "crop")
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError("crop must be a nonempty half-open rectangle inside the original image")
    size = (x1 - x0, y1 - y0) if resize is None else _tuple(resize, 2, "resize", 1)
    border = (0, 0, 0, 0) if pad is None else _tuple(pad, 4, "pad")
    left, top, right, bottom = border
    sx, sy = size[0] / (x1 - x0), size[1] / (y1 - y0)
    affine = [[sx, 0.0, left - sx * x0 + (sx - 1) / 2],
              [0.0, sy, top - sy * y0 + (sy - 1) / 2], [0.0, 0.0, 1.0]]
    return box, size, border, (size[0] + left + right, size[1] + top + bottom), affine


def transform_intrinsics(K, *, width: int, height: int, crop=None, resize=None, pad=None) -> list[list[float]]:
    """K_out = A @ K_in for the exact image geometry, including half-pixel offsets."""
    original = validate_intrinsics(K)
    *_, affine = _geometry(width, height, crop, resize, pad)
    return validate_intrinsics([[sum(affine[i][k] * original[k][j] for k in range(3))
                                 for j in range(3)] for i in range(3)])


def transform_image(image: Image.Image, *, camera_id: str, view_id: str, frame_mapping: dict,
                    intrinsics, crop=None, resize=None, pad=None, interpolation: str = "lanczos",
                    pad_color=(0, 0, 0)) -> tuple[Image.Image, dict]:
    """Return a new RGB image and receipt; never mutate input pixels or mappings.

    The pure-image source digest binds decoded RGB dimensions/mode/pixels, not a
    guessed source file. Use derive_image_file to bind actual encoded source bytes.
    """
    if not isinstance(image, Image.Image) or image.mode != "RGB":
        raise ValueError("image must be a Pillow RGB image (no implicit mode conversion)")
    for name, value in (("camera_id", camera_id), ("view_id", view_id)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be an explicit non-empty string")
    mapping = _mapping(frame_mapping)
    if not isinstance(interpolation, str) or interpolation not in INTERPOLATIONS:
        raise ValueError(f"interpolation must be one of {sorted(INTERPOLATIONS)}")
    color = _tuple(pad_color, 3, "pad_color")
    if any(v > 255 for v in color):
        raise ValueError("pad_color channels must be in [0,255]")
    original = validate_intrinsics(intrinsics)
    box, size, border, output_size, affine = _geometry(*image.size, crop, resize, pad)
    result = image.crop(box)
    if result.size != size:
        result = result.resize(size, resample=INTERPOLATIONS[interpolation])
    if any(border):
        result = ImageOps.expand(result, border=border, fill=color)
    digest = hashlib.sha256(f"RGB:{image.width}x{image.height}:".encode() + image.tobytes()).hexdigest()
    receipt = {"schema": TRANSFORM_VERSION, "transform_version": TRANSFORM_VERSION,
               "camera_id": camera_id, "view_id": view_id, "original_sha256": digest,
               "original_hash_kind": "decoded-rgb-dimensions-and-pixels",
               "original_width": image.width, "original_height": image.height,
               "crop_xyxy": list(box), "crop_convention": "integer-half-open",
               "resize": {"width": size[0], "height": size[1],
                          "scale_x": affine[0][0], "scale_y": affine[1][1]},
               "pad_ltrb": list(border), "pad_color_rgb": list(color), "interpolation": interpolation,
               "output_width": output_size[0], "output_height": output_size[1],
               "pixel_center_convention": "pillow-half-pixel", "pixel_affine": affine,
               "K_original": original, "K_effective": transform_intrinsics(
                   original, width=image.width, height=image.height, crop=crop, resize=resize, pad=pad),
               "frame_mapping": mapping, "temporal_transform": "identity",
               "implementation": {"library": "Pillow", "version": Image.__version__}}
    return result, receipt


def derive_image_file(source, output, **kwargs) -> dict:
    """Create a *new* lossless PNG, binding original encoded bytes and output bytes.

    Exclusive file creation rejects existing outputs, aliases, symlinks and hardlinks.
    The caller persists the returned JSON alongside the derived artifact. Neither
    images nor states/actions are overwritten, filled, filtered or reindexed.
    """
    source, output = Path(source).resolve(strict=True), Path(output)
    if source == output.resolve() or output.exists() or output.is_symlink():
        raise ValueError("derived output must be a new path, never the source or an existing artifact")
    if output.suffix.lower() != ".png":
        raise ValueError("derived output must be lossless .png")
    raw = source.read_bytes()
    import io
    with Image.open(io.BytesIO(raw)) as image:
        if image.getexif().get(274, 1) != 1:
            raise ValueError("EXIF orientation must be explicitly normalized with matching intrinsics first")
        image.load()
        result, receipt = transform_image(image, **kwargs)
    encoded = io.BytesIO()
    result.save(encoded, format="PNG")
    data = encoded.getvalue()
    with output.open("xb") as handle:
        handle.write(data)
    receipt.update(original_sha256=_hash(hashlib.sha256(raw).hexdigest()),
                   original_hash_kind="encoded-file-bytes", original_path=str(source),
                   output_path=str(output.resolve()), output_sha256=hashlib.sha256(data).hexdigest())
    return receipt
