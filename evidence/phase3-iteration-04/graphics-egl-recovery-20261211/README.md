# Private NVIDIA graphics recovery — finite evidence

This append-only evidence package records actual server discovery/probes, all
failed attempts and the separate review. It does **not** certify Isaac RTX, ray
tracing, physics, Episode, Quality Gate, HDF5 or full Phase3 acceptance.

## Current status

- Exact private580.95.05 graphics files were found in persistent storage. Earlier
  absence claims applied to tested default locations, not all storage.
- GLX ICD failed (ssh093); same full driver path failed (ssh096). In ssh097 the
  functional driver-selection change is GLX→EGL ICD, while diagnostic verbosity
  and output directory also differ. NVIDIA RTX5090/580.95.05 enumerates, exit0.
- Saved private configuration repeats successful Vulkan enumeration (ssh098).
- Standalone NVIDIA EGL1.5/GL4.6 pbuffer succeeds (ssh109), exact32×32RGBAred pixels.
  Separate review independently decoded all1024pixels and verified both hashes.
  These pixels are OpenGL clear/readback, **not Vulkan-rendered or ray-traced RGB**.
- Earlier pixel attempts fail at missing generic EGL loader and diagnostic ctypes
  typing; both are retained.105→109 is not a single-variable experiment.
- Current96ee524 fullCI completed: push48784274678 SUCCESS2900passed/35skipped/
  161subtests/662.61s; PR48784282266 SUCCESS2934passed/36skipped/161subtests/709.63s.
  Separate trees, no combined denominator; skips notPASS. This new documentation
  commit needs its own CI; no reassignment of earlier green results.
- Tested server47c0843, documentation parent96ee524; src/tools/tests identical.
- PRoot remains explicitly selected for scene-expert execution, weak isolation;
  bwrap repair is not the only execution prerequisite. Prior finite8/8IPC and
  31/0regression unchanged. Old bwrap-only Native smoke still failed.

## Review and correction provenance

[Separate review](independent-graphics-recovery-review-01/report.md) accepts finite
raw evidence, not independentGPU rerun or transitive runtime attestation. It found
narrative hash transcription/scope errors. The corrected
[report](graphics-recovery-closeout-01/report.md),
[original report](graphics-recovery-closeout-01/report-before-independent-corrections.md)
and [correction receipt](graphics-recovery-closeout-01/independent-correction-receipt.json)
are all retained. Functional-only single-variable wording is clarified here.
Raw results/logs/PNG were not rewritten. Optional LD_DEBUG symbol messages are not
proved fatal root causes. No fabricated GL/Vulkan symbols are used.

## Configuration and rerun

Server config `/opt/data/private/datafarm-i04-resume-20261211/environment/graphics-egl-icd-01`;
ICD points to actual matching `libEGL_nvidia.so.580.95.05`, SHA256
`61c0af2564d68b9ba52e0c8809fee0119d32abfa8967070139df3d0d1c51c0e9`.
Driver manifest hashes36existing top-level files/585251464bytes; no binary package
is committed and the manifest is not an immutable complete transitive closure.
The genericGLloader path also needs existing `graphics/lib` for the EGLpixel probe.

Minimal same-installation Vulkan command is in the corrected report. Pixel probe
scripts require the recorded private Python/PyOpenGL/Numpy/Pillow and matching
library paths from ssh109, with a **new output directory**. Never rerun inside
original output IDs. The first pixel attempt failed before structuredresult;
its raw log is retained instead. Source01 LF and02 CRLF are byte-hashed originals.

## Remaining actual gate / resources

Current private Vulkan/EGL probes PASS, **Isaac RTX NOT EXECUTED on recovered path**.
Current independent fullIsaac runtime is NOT QUALIFIED. The historical interpreter
link failed resolution and scoped metadata scans do not establish comprehensive
package absence. Strict official rawdependency conflicts persist (Sim fsspec==2026.2
versus Laboverride>=2026.6; Simurllib3==2.7 versus Lab>=2.8). No userapproval of
compatibility-policy exception, metadata edits or securityfloor downgrade.

G1/G4 BLOCKED; genuineIsaac C/Q→Episode→RGB/IDs→quality→HDF5/readback NOT EXECUTED.
No newinstall, globalPython/torch/CUDA/driver change, GPUallocation, physicalcapture,
training orLLMAPIcall. Global versions remeasured unchanged (ssh110). Timed-out
read-onlydu query102 was terminally rechecked103; no duplicate/retry. Last owned
canary processcheck112 empty, SSHclosed. KeepPR60Draft; no merge/tag/freeze/Phase4.

Raw archive transfer7542bytes SHA256
`a1027cb525094cb637636161f8a54dd390cae4bec0b2a892484985a2f1a76d43`.
`index.json` maps exact copies/bytes/hashes, not signed server attestation. All
possible deliverable data is simulation-synthetic, never real-ready.
