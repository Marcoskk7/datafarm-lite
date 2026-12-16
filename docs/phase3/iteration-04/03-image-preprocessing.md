# Image capture and preprocessing

## Boundaries

1. **Simulator capture:** retain original RGB, native dimensions, intrinsics/extrinsics
   and source frame/control-step association for each configured camera. Camera IDs
   are exact opaque identifiers, not instructions about head/wrist roles.
2. **HDF5 export:** no default crop, padding, model-specific resize or three-view
   composition. Export and quality use the existing Camera IR.
3. **View extraction:** use the declared physical camera or virtual view and explicit
   geometry. `camera_id` identifies the source camera; `view_id` identifies a declared
   observation view. Multiple views may refer to one source camera.
4. **Model preprocessing:** belongs to the model adapter. PI0.5 `dataset.py` uses triple-view input and `resize_with_pad(224, 224)` are model requirements,
   not generic capture requirements.
5. **Derived image transforms:** opt-in, source-bound, spatial-only transformations.
   Raw pixels and state/action labels are never overwritten or reindexed.

This fork produces synthetic simulation data, not real-ready data. CPU fixtures do
not prove physical correctness, appearance quality, GPU capture or dataset admission.

## SAPIEN legacy replay: explicit per-camera optical changes

The existing `datafarm.white-replay/1` schema accepts:

```json
{
  "schema": "datafarm.white-replay/1",
  "camera_overrides": {
    "camera.inspection": {"fov_scale": 0.65},
    "camera.overhead": {"fov_scale": 1.0}
  }
}
```

`fov_scale` is a finite positive **focal-length multiplier**, not a multiplier of
angular FOV: `fx_used = f * fx_original`, `fy_used = f * fy_original`. Principal point,
skew, pose and dimensions are not changed. Factors below one widen the view; factors
above one narrow it. Exact IDs are matched against the SAPIEN camera component's
nonempty name, with entity name as an explicit runtime-ID fallback. No substring,
fnmatch, inferred camera role, implicit head/wrist set or arbitrary-name heuristic is
used. An unselected camera is not patched, even if its name contains `wrist`.

Each runtime camera record preserves `camera_id`, `K_original`, `K_effective`, the
backwards-compatible `K_used`, width/height, `fov_scale`, `selection_source`,
`transform_version = datafarm.camera-focal-scale/1` and application count. Repeated
renders do not compound the scale. A reset to the baseline is reapplied; targeted
recalibration/dimension changes or duplicate/empty runtime IDs fail. Requested but
unobserved IDs fail the replay check. Full matrix comparison catches changes to
principal point/skew, not only focal lengths. This optical replay is a new render
input, not an untouched raw capture or an image-space crop.

### Intentional compatibility change

A non-unit scalar-only `wrist_fov_factor` is **rejected**: there is no safe implicit
selection when arbitrary IDs must remain opaque. Existing configs must add either:

```json
{"wrist_fov_factor": 0.65, "legacy_camera_ids": ["camera.inspection"]}
```

or explicitly opt into the historical H3 adapter preset:

```json
{"wrist_fov_factor": 0.65, "legacy_camera_preset": "h3-legacy-t-layout-v1"}
```

That preset selects exactly `cam_left_wrist` and `cam_right_wrist`, not all names
containing a token. Different IDs must use the explicit list or per-camera mapping.
The legacy scalar range remains [0.3, 1.0]; unit scalar/no-op remains valid. Overlapping
legacy/per-camera targets and conflicting selectors fail validation. Deprecated
`install_wrist_fov` accepts explicit `camera_ids` or `preset`; its check wrapper also
requires IDs. Old historical receipts are not rewritten or retroactively certified.

## General spatial transform helper

`src/datafarm/render/image_transforms.py` provides:

- `transform_image(Pillow_RGB, ...) -> (new_image, receipt)` for in-memory pixels.
- `derive_image_file(source, new_png_path, ...) -> receipt` for lossless file output.
- `transform_intrinsics(K, width=..., height=..., ...) -> K_effective` for geometry.

Example (the frame mapping must come from the actual capture/manifest, not a guess):

```python
receipt = derive_image_file(
    raw_path, new_derived_path,
    camera_id="camera.inspection", view_id="view.detail",
    intrinsics=[[100, 3, 4], [0, 80, 2], [0, 0, 1]],
    frame_mapping={"frame_index": 7, "control_step": 12,
                   "state_index": 12, "action_index": 12, "timestamp_s": 0.2},
    crop=(2, 1, 8, 5), resize=(12, 4), pad=(1, 2, 3, 4),
    interpolation="nearest",
)
```

Coordinates and ordering:

- Original/resize/output dimensions are `(width, height)`.
- Crop is integer half-open `(x0, y0, x1, y1)`, strictly inside the source bounds.
- Resize gives the exact post-crop dimensions; omitted means no resize.
- Padding is nonnegative `(left, top, right, bottom)`, applied after resize.
- Supported interpolation names are Pillow resampling names in lowercase: nearest,
  box, bilinear, hamming, bicubic, lanczos. Default lanczos affects only an explicitly
  requested resize; it does not introduce a default target size.
- Input must already be RGB. EXIF orientation is not silently applied: a file with
  nontrivial orientation is rejected until explicit normalization/calibration.

### Intrinsics and pixel-center convention

For `sx = resized_width / cropped_width`, `sy = resized_height / cropped_height`,
Pillow's half-pixel sampling convention maps a source pixel center to:

```text
u_out = sx * (u_in - x0 + 0.5) - 0.5 + left
v_out = sy * (v_in - y0 + 0.5) - 0.5 + top
A = [[sx, 0, left - sx*x0 + (sx-1)/2],
     [0, sy, top - sy*y0 + (sy-1)/2], [0, 0, 1]]
K_effective = A @ K_original
```

This preserves asymmetric focal lengths, off-axis principal points and skew. Poses
and distortion models are not changed or invented. The helper validates finite
3x3 pinhole K, positive focal lengths and bottom row [0,0,1]. It is not a lens
undistorter or a replacement for calibration. Different raster conventions must
not reuse this version without matching geometry.

### Provenance and preservation

Receipts record schema/transform version, original SHA256 and hash kind, camera/view
IDs, source width/height, crop coordinates/convention, resize/scales, padding/color,
interpolation, output width/height, pixel affine/convention, original/effective K,
unchanged frame mapping and Pillow implementation version. File derivation also
records source/output paths and output SHA256. The pure helper hashes a documented
`RGB:<width>x<height>:` prefix plus decoded RGB bytes; file derivation hashes actual
encoded source bytes. These are distinct hash kinds, never interchangeable.

`frame_index`, `control_step`, `state_index`, `action_index` are required nonnegative
integers. A terminal observation may set `action_index: null` only with
`action_status: "terminal_observation"`. Optional timestamp must be finite and
nonnegative. Extra finite JSON mapping evidence is retained. The helper cannot
infer missing alignment or prove that supplied indices match source actions;
upstream capture/export checks retain that responsibility. No temporal interpolation,
silent frame fill, segment stitching or quality admission is performed here.

The input Pillow object is not modified. File output must be a **new** `.png` path;
existing files, source aliases, symlinks/hardlinks and source/output equality are
rejected. Exclusive creation protects against a concurrent output appearing after
validation. The caller saves the returned JSON beside the derived artifact. This
helper is deliberately opt-in and is not wired into default raw RGB/HDF5 export.

## H3 compatibility boundary

H3 `layout: "t3"` remains the explicitly documented **h3-legacy-t-layout-v1** preset:
1280x1080 active raster, head panel above two 640x360 panels. The H3 module reports
that preset and its `h3-adapter-only` scope. H3 references explicitly map `real.head`,
`real.left`, `real.right` source videos to layout slots; an optional `layout_preset`
may select the same legacy preset. Omission keeps the historical adapter default;
unknown presets fail. No camera roles are inferred from arbitrary filenames/IDs.

The existing H3 raster/selection algorithms are not generalized or rewritten. Its
wide-wrist crop still uses historical fractional ffmpeg crop and lanczos scaling;
it now records layout/version, source clip hashes, interpolation, output dimensions
and identity assembled-frame mapping. **Do not treat that legacy H3 image as a
calibrated raw RGB view.** It does not use the Pillow half-pixel transform receipt.
No H3 names, layout or reference budget constrain core RGB/HDF5. See the H3
`BUNDLE-SCHEMA.md` for the adapter contract.


The [H3 bundle schema](../../../src/datafarm/adapters/render/h3/BUNDLE-SCHEMA.md)
is consumer-specific. Automatic VLA crop selection is not implemented. Projection
qualification detects out-of-frame geometry only, not visibility or occlusion.
See the [stage summary](../README.md) for current execution limits.
