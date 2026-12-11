# Actual PRoot Native smoke, 2026-12-11

Source `939af04610ff5c4a591ec45b755b7484dbac0662`, before the current main merge.
Original `tools/reproduction.py native` exit0; separate `verify` exit0, PASS20/20.
[Independent readback receipt](server-verify-03.json).

Server run: `/opt/data/private/datafarm-i04-resume-20261211/evidence/native-proot-reproduction-03`.
Separate receipt: `/opt/data/private/datafarm-i04-resume-20261211/evidence/native-proot-verify-03.json`.
HDF5 SHA256: `239d708bda493f514c527e1ebbe6b677a257be234aec8ccca405ecc6c39165f5`.
Restored closure:340files/73090835bytes, manifest
`bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b`.

Scope is historical short fixed-scene TCP displacement:26states/25actions,
offline state playback (legacy decoded MP4 RGB plus independent terminal capture).
It is simulation synthetic data, NOT full47mmgrasp, action replay, online RGB,
Isaac RTX, Holdout or Phase3 completion. PRoot is weak isolation, security_boundary=false.

Native01 failed portable Episode schema: full dependency filesystem paths were
mistakenly serialized into IR. Native02 produced Episode/Judge but playback failed
because private ffmpeg loader paths lacked pulse/BLAS libraries. Native03 used the
portable dependency digest fix and private loader paths; neither failure was erased.
No global Python, CUDA or driver packages were modified.

Full CI at939af04: run48809960151 SUCCESS,2950passed/35skipped/161subtests/678.41s.
This is not merged-source CI. Current merge requires fresh regression/CI/server evidence.

Minimal source-specific rerun, with the recorded private environment active and a **fresh** output:

```bash
R=/opt/data/private/datafarm-i04-resume-20261211
python -B tools/reproduction.py native \
  --restored /opt/data/private/datafarm-hostb-recovery-20261209-2109/.restored-native.restore-bb10870458c382cc \
  --expert-runtime "$R/environment/expert-runtime-proot-python312.json" \
  --output "$R/evidence/<fresh-run-id>"
python -B tools/reproduction.py verify --run "$R/evidence/<fresh-run-id>" \
  --output "$R/evidence/<fresh-verify-id>.json"
```

Full external logs and non-Git data are retained under
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/`:
`native-proot-cli-software-20261211/` and `server-resume-25262-20261211/ssh-command-115.json` through133.
Credentials are not included. New merged-source runs use full PROOT_COMPAT canaries;
old dictionary runs retain their older evidence scope, never upgraded retroactively.
