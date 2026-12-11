# Private NVIDIA graphics recovery — 2026-12-11

## Actual progress (not full Isaac qualification)

- Source checkout clean47c0843; local documentation96ee524, src/tools/tests identical.
- New current96ee524 fullCI: push48784274678 SUCCESS2900passed/35skipped/161subtests/
  662.61s; PR48784282266 SUCCESS2934passed/36skipped/161subtests/709.63s.
  Different trees; skips notPASS. Original logs and PR comment are retained.
- Earlier limited searches found no active system graphics/ICD. Wider scoped persistent
  project discovery found the exact580.95.05 driver package under
  `/opt/data/private/datafarm-stack-20261118/driver-extract/NVIDIA-Linux-x86_64-580.95.05`.
  Therefore do not infer the graphics binaries are absent everywhere. System default
  loader still lacks a working graphics binding; no system driver modification.
- Explicit privateGLXICD failed (ssh093). Full driver LD path failed too (ssh096).
  ssh097 keeps that full driver path, package and loader; only changes the ICD
  library entry to actual `libEGL_nvidia.so.580.95.05`. It successfully creates a
  Vulkan instance and enumerates NVIDIA RTX5090, driver580.95.05, exit0.
- Private saved configuration under new `environment/graphics-egl-icd-01` repeats
  successful Vulkan enumeration (ssh098). Exact ICD SHA61c0af2564d68b9ba52e0c8809fee0119d32abfa8967070139df3d0d1c51c0e9.
- Genuine standalone NVIDIA EGL OpenGL pbuffer canary03 passes (ssh109): EGL1.5,
  GL4.6/NVIDIA580.95.05, rendererRTX5090, exact32x32RGBA red pixels with readback/hash.
  Raw pixel SHA4ab589b8423c13f8f33994356d5b696d9b3b56d968e1939f2088c53b5149e6cf,
  PNG SHAce75997479da8e0c9f1239e8e04ff1e4758a1af985d2540f78585ed848132cde.
  Local PNG decode verified dimensions/every pixel and PNG hash, not independentGPU rerun.
- First pixel attempt failed because generic libEGL.so.1 loader was not on selected
  path (ssh105/106); adding existing private graphics/lib resolves that import.
  Second attempt fails due diagnostic ctypes EGLDisplay conversion (ssh107).
  Script02 fixes only return typing; new thirdoutput succeeds. Old failures retained.
- `LD_DEBUG` optional symbol lookup messages are retained; not proved fatal cause.
  Do not build fake malloc/GLX symbols, remove geometry or substituteCPU rendering.
- Driver manifest hashes36existing top-level files585251464bytes. This is not a
  transitive immutable dependency closure or independent remote rehash.
- GlobalCUDA12.1/torch2.3cu121/driver580.95.05 remeasured unchanged (ssh110).
  No globalinstall, symlink mutation, CUDA/torchupgrade, extraGPUallocation, physical
  simulation or actualdataset capture. Final no-ownedcanary check ssh112, SSHclosed.

## Correct current boundaries / next action

PRoot remains explicitly selected, realIPC8/8/scoped31regression passed with
weakisolation. Current Vulkan/EGL probes PASS for the explicit private configuration.
**Isaac RTX itself remains NOT EXECUTED on this recovered path**; pbuffer is not
Isaac rendering or ray tracing, so G1/G4 remain BLOCKED.

Raw official dependency conflict remains under the fixed Lab3.0/Sim6.2 policy:
fsspec==2026.2 vs Laboverride>=2026.6; urllib3==2.7 vs Lab>=2.8.
No approved rawpipcheck waiver/metadataedit/securitydowngrade. Need corrected
publication or explicit user policy decision; do not forge readiness. Existing
November private Isaac environment has broken Python symlink and lacks required
current closure (torch/Newton metadata not found in scoped scan); it is historical,
not an independently ready environment. Do not inherit it wholesale or run full
Isaacqualification with a fabricated PASS. The large du read102 timedout;103
observed that exact processgone, no rerun or duplicate.

Next formal full task must use an independent current Lab/Sim/TorchCUDA13/Newton
Python3.12 environment, exact sourcepin, honest dependency checks, explicitprivate
NVIDIA graphics config and selected PRootruntime. Then genuine C/Q→Episode→RGB/IDs→
QualityGate→HDF5→independentreadback. No tag/freeze/Phase4/holdout/training yet.

## Minimal repeated Vulkan probe (same private installation)

```bash
R=/opt/data/private/datafarm-i04-resume-20261211
D=/opt/data/private/datafarm-stack-20261118/driver-extract/NVIDIA-Linux-x86_64-580.95.05
OUT=$(mktemp -d "$R/evidence/vulkan-egl-recheck-XXXXXX") || exit 1
env VK_ICD_FILENAMES="$R/environment/graphics-egl-icd-01/nvidia_icd.json" \
  XDG_RUNTIME_DIR="$R/environment/graphics-egl-icd-01/xdg-runtime" \
  LD_LIBRARY_PATH="$D:$R/environment/sysroot/usr/lib/x86_64-linux-gnu" \
  timeout 30 "$R/environment/sysroot/usr/bin/vulkaninfo" --summary > "$OUT/stdout.log" 2>&1
CODE=$?
cat "$OUT/stdout.log"
printf 'exit=%s; evidence=%s\n' "$CODE" "$OUT"
(exit "$CODE")
```

This rechecks private graphics enumeration only; do not relabel it Isaac PASS.
Exact commands/source/hash/rawlogs are in ssh091..112 and this folder/index.json.
Archive transfer SHA a1027cb525094cb637636161f8a54dd390cae4bec0b2a892484985a2f1a76d43.
