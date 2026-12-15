# Current Episode measurements — v3 binary geometry

This document describes `episode-measurements/3`. The filename is retained for
existing documentation links; it does **not** imply v1 data compatibility. Current
production uses a static binary geometry catalog and a complete dynamic transform
stream, not JSON subtree compression or a legacy geometry expansion adapter.
Historical evidence remains preserved, but this interface does not promise to
read or migrate historical measurement formats.

The optional measurement envelope is embedded in a measured scene Episode.
`source_episode_sha256` hashes the Episode excluding only `episode_measurements`
to avoid circular binding. `trace_sha256` binds states, actions, contacts, events
and termination. `source_binding` records the Episode identity, scene, assets,
runtime and source hashes. Integrity hashes are not independent attestation or
proof of physical correctness.

## Capture and data layout

The trusted composition root supplies `NewtonMeasurementCapture(..., store=store)`
to `record_scene_episode`. Capture and Episode use the same ArtifactStore.
Newton/MJWarp capture reads the actual solver output within an exclusive eager
control cycle. CUDA graphs and decimation other than one are explicitly
unsupported: Python graph-construction callbacks do not observe graph replay.
A changed capture configuration requires its own evidence; do not retrofit old
samples or silently change a paired experiment.

The envelope retains:

- `units`: metres, radians and seconds;
- `configured_substeps`, backend versions/module hashes and capture configuration;
- `hard_substeps`: ordered control/substep clocks, post-solver sampling, contacts,
  raw joint q/qd and distinct address maps, body COM and geometry source channels;
- `geometry_catalog`: `{schema: "binary-geometry-catalog/2", entries: {...}}`;
- `geometry_transforms`: each recorded substep's timestamp and active shape mappings;
- `geometry_unavailable`: missing-source/shape diagnostics with source mapping,
  clock, availability and reason;
- explicit `coverage` and `unavailable_reason`, source/trace bindings and the
  effective Binary resource-policy snapshot.

### Static catalog

Each immutable entry contains `geometry_id`, `geometry_source`, `source_identity`,
`shape_type`, a complete 4×4 `local_transform` and `geometry_hash`. Mesh entries
contain array descriptors; analytic plane entries instead contain mutually
exclusive `analytic-plane/1` normal, offset and unbounded extent. Vertices are local, not duplicated world-coordinate lists.
Array descriptors contain ArtifactRef, original dtype, shape, payload `nbytes`
and NPY `file_bytes`. Static arrays are published through `ArtifactStore.put_file`
and read through `open_verified_file`; NPY uses no pickle.

Preserve vertex order, source precision and topology. Mesh topology is either
original triangle indices or original polygon face counts and indices; polygon
sources are not silently triangulated. Scale must be represented exactly once,
in vertices or affine, never both. Affines preserve shear and reflection.

A static geometry change creates a new content-bound ID. Historical revisions
stay in the catalog; each substep selects one active revision per
`(geometry_source, source_identity)`, not every historical revision. Hashes bind
entry metadata and referenced array hashes. Store verification additionally
checks file bytes, NPY header/shape/dtype, finite vertices and topology validity.

### Dynamic transforms and three independent sources

Each dynamic sample contains `control_step`, `substep_index`, `time_s` and
`shapes`. Each shape records `geometry_id`, `body_pose`, `shape_transform` and
`source_mapping`. World vertices are resolved only when explicitly requested:

```text
V_world(t) = T_world_body(t) × T_shape(t) × T_local × V_local
```

| Source | Meaning and boundary |
| --- | --- |
| `cooked_geometry` | Compiled MJWarp collision mesh or box support geometry, with compiled geom-local transforms and solver body output. Not the original visual surface. |
| `source_geometry` | Composed USD local points and original topology, with body-relative affine. USD/physics body-frame equivalence and time-sampled authoring require qualification. |
| `backend_source_geometry` | Newton retained imported shape source, topology and scale. Distinct from both USD authoring data and cooked collision geometry. |

Analytic infinite collision planes retain their native plane equation and unbounded extent,
without invented finite vertices or AABBs. They remain separate from the finite USD
ground display mesh. Vertex-only Judge receipts reject analytic planes explicitly;
use the explicit plane resolver when numeric plane evidence is required.

Equal arrays do not make these sources semantically interchangeable. Unsupported
shapes and missing body mappings remain explicit unavailable evidence. An
unmapped USD mesh is not automatically a static world-body mesh. A static-world
binding requires explicit absence of rigid/articulation ancestors and time samples;
its complete USD world affine is retained. Other missing mappings remain unavailable.
Current source coverage must be reported from actual capture diagnostics.

## Binding, integrity and partial evidence

`bind_measurements(episode, capture, store=store)` checks capture policy and source
bindings, validates clocks/metadata, then verifies all static Binary artifacts at
the binding boundary without expanding world geometry. Assertion-style consumers
validate metadata without copying the measurement tree or reading all Binary
files. Metadata consistency alone does not certify artifact existence/content.
Public validation returns a detached result.

For complete coverage, every action has the configured number of ordered solver
substeps. Duplicate, missing, out-of-range and mis-timed samples are rejected.
Geometry transform clocks must match `hard_substeps`. Available channel shapes
must match the corresponding transform IDs, poses, source and mapping.

Partial coverage permits recorded gaps, not contradictory available evidence.
Missing known shapes require concrete source/mapping diagnostics; anonymous
channel reasons do not substitute for known shape evidence. Partial/unavailable
channels cannot claim complete coverage. Preserve already written artifacts and
unsealed capture evidence on binding/export failure; do not report incomplete
capture as PASS or discard a terminal sample to fit a budget.

## Explicit Binary resource policy

Binary geometry has its **own** trusted policy. The old JSON measurement transport
policy does not control these limits. In particular, a historical 500M-node policy
is not evidence that the same limit applied to a new Binary run. Episode byte
caps, Judge IPC/CPU/memory limits and image-capture budgets remain separate.

Current Binary defaults are:

| Limit | Default | Charged resource |
| --- | ---: | --- |
| `max_wire_bytes` | 16 MiB | Serialized geometry descriptors and transform metadata |
| `max_artifact_bytes` | 1 GiB | Combined static arrays and dynamic matrix file bytes |
| `max_expanded_bytes` | 256 MiB | Static validation or explicitly requested array/world-resolution working data |
| `max_nodes` | 1,000,000 | Actual descriptor/transform or requested-resolution complexity |
| `max_depth` | 32 | Descriptor structure depth |
| `max_catalog_entries` | 100,000 | Immutable catalog entries, including retained revisions |

These are software resource defaults, not physical acceptance thresholds or a
whole-process RSS guarantee. Budget failures carry observed/max values and a
processing stage; geometry/source and control/substep identity are included where
available. Array publication, catalog sealing and requested world resolution have
distinct charging stages.

Policy files have the exact shape below and must specify every limit as a positive
integer. Unknown fields, duplicate JSON keys, booleans and incomplete limits are
rejected.

```json
{
  "schema": "binary-geometry-policy/1",
  "limits": {
    "max_wire_bytes": 16777216,
    "max_artifact_bytes": 1073741824,
    "max_expanded_bytes": 268435456,
    "max_nodes": 1000000,
    "max_depth": 32,
    "max_catalog_entries": 100000
  }
}
```

The APIs live in `datafarm.kernel.measurement_geometry_codec`:

```python
limits = read_binary_geometry_policy(policy_path)
with binary_geometry_scope(limits):
    setup.update(binary_geometry_binding())
    # Construct capture, publish arrays, export and bind within this trusted scope.
    capture = NewtonMeasurementCapture(node_ids, store=store)
    # ... actual capture ...
    raw = capture.export(episode)
    bound = bind_measurements(episode, raw, store=store)
```

`current_binary_geometry_limits()` returns a detached complete effective policy;
nested scopes restore their predecessor even on exceptions.
`binary_geometry_binding()` returns `binarygeometrylimits_sha256`, and
`require_binary_geometry_binding(source)` compares that hash to the current
trusted context. Binary Episode setup, raw capture, bound envelope and measurement
source binding carry the policy hash. Raw/bound capture also carries
`effective_binary_geometry_limits`, which must match the trusted context.
Non-geometry CPU measurement fixtures need no Binary policy fields.

**Metadata never authorizes its own limits.** Do not initialize a scope from an
Episode snapshot. The host selects the policy; each subprocess, including the
Judge worker and RTX child, must receive that same trusted policy out of band and
enter the scope before validation. A hash or CLI declaration alone is not proof
of propagation; verify effective child execution independently.

## Judge and physical interpretation boundaries

Judge projection retains source-bound measurements and their digest. Descriptor
paths may be checked without expanding geometry; numeric world-geometry evidence
requires explicit, verified store resolution. Missing Binary files or unavailable
geometry cannot masquerade as valid containment/support evidence.

Raw q/qd are solver coordinates, not automatically scalar robot hinge positions;
free/ball/D6 joints need their source-bound address/type interpretation. Contacts
are collision-buffer evidence, not a guarantee of post-integration contact poses,
stable support or task success.

`verify_geometry_pose=True` optionally compares recomposed compiled poses with
CPU `mj_kinematics` on copied post-step MJWarp qpos. It does not advance physics
or mutate live solver buffers. Residuals, unavailable shapes and no-threshold
semantics remain explicit. This does not certify original mesh fidelity, collision
safety, force support or successful grasping.

Failed/timeout execution and `LOCAL_IK_NONCONVERGENCE` remain failures. Diagnostic
Judge execution must not promote them to task acceptance. Source-pinned runtime
changes require the appropriate new verification/freeze; do not silently reseal
an old frozen Judge.

## Qualification status

Current resource verification has actual saved-data and new-capture evidence,
not only fixtures. Checkpoints534/546 verified236 static arrays and288 dynamic
samples across three geometry sources, with zero reconstructed-world numerical
residual. New Q6 checkpoint540 produced40 RGB/native Instance Segmentation pairs,
including independent terminals, and passed independent HDF5 pixel/time/tail and
camera-binding readback. Segmentation remains a hash-bound sidecar.

Current540 geometry was also explicitly consumed by an isolated Judge Worker in
diagnostic554:three sources at first/middle/last samples, nine numeric requests.
The diagnostic predicate passed; the original `LOCAL_IK_NONCONVERGENCE` remained
an execution timeout and the Episode remained unchanged. This is not a frozen
task-Judge acceptance. A separate existing exactly source-bound Native Episode
passed production frozen Judge evaluation552 with stage CPU/RSS diagnostics;
it does not certify540's missing task-contract binding.

See [the resource verification report](../phase3/iteration-04/05-isaac-lab-e2e.md)
for evidence locations and boundaries. Historical Q2/Q3 and Q6 failures remain
failed, and old2.23GBJudge execution is outside the current scope. Representation
losslessness does not establish universal native physical fidelity or successful
grasping. All outputs are **simulation synthetic data**, not real-ready data or
demonstrated VLA training utility. Do not repeat valid captures merely to replace
historical failures.

## Dynamic transform stream

Current producers publish `binary-transform-stream/1` through
`publish_binary_transform_stream()`. Static catalog entries remain separate for
`cooked_geometry`, `source_geometry` and `backend_source_geometry`. Each stream
has sorted `geometry_ids`, ordered samples with `control_step`, `substep_index`,
`time_s` and `geometry_indices`, and a SHA-256-bound NPY descriptor. Its matrices
are little-endian float64 with shape `[record_count, 2, 4, 4]`: body pose followed
by shape transform, in original sample/shape order. `stream_hash` seals all other
stream fields. No transform occurrences, vertex order or face indices are removed.

Hard substep channels reference `transform_record_index` instead of duplicating
matrix lists. The catalog retains source identity and local transforms. World
vertices are reconstructed only for explicitly requested geometry and samples.

- `validate_binary_transform_metadata()` checks descriptor, clocks, indices,
  seals and budgets without reading binary files.
- `validate_binary_geometry_stream()` verifies static and dynamic file hashes,
  headers and every matrix. Dynamic arrays are read in bounded chunks, not as a
  complete Python list tree.
- `resolve_binary_transform_sample()` reads the requested sample;
  `resolve_binary_geometry_stream_world()` resolves its mesh or analytic plane.
- Empty catalogs can only represent explicit partial failure with a nonempty
  reason and zero matrix records. They cannot claim complete coverage. Zero
  actions require zero samples; this is not evidence of dynamic execution.

These are current production interfaces, not legacy adapters. Saved-record
repacking, when authorized for diagnosis, belongs outside the production tools
and must retain parent hashes and original results. A new representation passing
software or readback checks does not retroactively pass the original experiment.