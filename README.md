# DataFarm Lite

DataFarm Lite generates synthetic, action-labelled robot episodes in simulation. The input is a
[task request in YAML](docs/ir/request.md), not a real calibration recording. The default simulation
path uses Isaac Lab 3.0 with Newton/MJWarp. Native MuJoCo is available for scene qualification and
trusted local rollout probes. Visual observations are replayed from recorded simulator state; where
supported, exports pair camera frames with the executed action intervals in HDF5.

This MIT-licensed fork is based on [PyRUA-DataFarm](https://github.com/DAGroup-PKU/PyRUA-Lean/tree/DataFarm)
at `d788388`. The upstream [paper and results](https://dagroup-pku.github.io/PyRUA-Lean/DataFarm/)
refer to a different pipeline. The fork does not require real calibration videos or H3/Seedance, does
not provide a pi0.5 training quickstart, and does not produce real-ready data.

## Contents

- [Installation](#installation)
- [Quickstart](#quickstart)
- [Phase 3: grasp, replay and capture](#phase-3-grasp-replay-and-capture)
- [Quick Check](#quick-check)
- [Repository layout](#repository-layout)
- [Documentation](#documentation)
- [Limitations](#limitations)
- [Citation](#citation)
- [License and acknowledgements](#license-and-acknowledgements)

## Installation

Use Linux (or WSL for a compatible local check), Git and Python 3.11+. Use Python 3.12
for the documented native MuJoCo path. Install FFmpeg for media checks and install or provision
Isaac Lab separately when using the Isaac path.

```bash
git clone https://github.com/Marcoskk7/datafarm-lite.git
cd datafarm-lite
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev,workflow]'
datafarm doctor --profile core
```

For native MuJoCo probes, install `python -m pip install -e '.[dev,workflow,mujoco]'`.
Supply the simulator environment, pinned robot asset package and SimReady cache
required by the chosen backend. See [deployment](docs/deployment.md) and
[scene assembly](docs/reference/scene-assembly.md). A core doctor pass does not exercise the
GPU, a model request or a real rollout.

## Quickstart

1. **Start with a YAML request.** Use [`examples/request/plate-drawer-airbot.yaml`](examples/request/plate-drawer-airbot.yaml)
   as a starting point. No MP4 or calibration episode is required.
2. **Prepare and qualify the scene.** Use a compatible Isaac Lab Python environment for the
   Isaac route. For a known layout, run the `prepare → plan → check` sequence in
   [scene assembly](docs/reference/scene-assembly.md). For agent-authored layouts, use
   [`tools/scene_author.py`](docs/reference/scene-assembly.md) with the YAML request,
   a deployment-local agent config and the installed asset/runtime bindings. The native
   backend has its own [MuJoCo qualification and trusted-rollout guide](docs/reference/native-mujoco.md).
3. **Record, verify and optionally render.** Use the qualified scene for
   [episode recording](docs/reference/scene-rollout.md). Treat scene qualification, rollout
   recording and task success as separate checks; an independent frozen Judge is required for
   task acceptance. For visual data, follow [the render and replay contract](docs/ir/render-spec.md)
   and [the image/action HDF5 export conventions](docs/reference/b-control-interfaces.md#8-hdf5-export-conventions).
   Verify that the intended consumer can read one complete episode before scaling up.

## Phase 3: grasp, replay and capture

Start with the [Phase 3 entry guide](docs/research/iteration-03/README.md) for the
AIRBOT G2 47 mm block grasping work, replay/export entry points and camera boundaries.
The [original fixed-scene report](docs/research/iteration-03/iteration-03-final-delivery.md)
records one repository CaP generation, one candidate and **3/3 public Dev attempts**
with identical fixed-scene state traces. This is not Holdout, a generalization success
rate, speed compliance or dataset admission. Outputs are **simulation-synthetic,
not real-ready data**; later software fixes do not rebind those historical episodes.

For a minimal current-checkout infrastructure reproduction, run the following in
Linux/WSL with an already qualified native Python environment and the verified
**Phase 2 native-smoke resource closure**. Set the four absolute paths yourself;
`RUN` must be new and outside the checkout. Source alone does not contain the private
assets, selected Expert or frozen Judge. See the [full deployment/restore sequence](docs/reproduction/06-reproduction-entrypoints.md)
if these prerequisites are not available.

```bash
set -euo pipefail
: "${REPO:?set absolute checkout path}"
: "${NATIVE_PYTHON:?set absolute native venv Python path}"
: "${RESTORED:?set verified restored native-smoke directory}"
: "${RUN:?set new absolute run directory outside Git}"
cd "$REPO"
export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
git rev-parse HEAD
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_PYTHON" -B tools/reproduction.py \
  native --restored "$RESTORED" --output "$RUN"
# Separate readback invocation; do not treat the producer result as acceptance.
"$NATIVE_PYTHON" -B tools/reproduction.py verify --run "$RUN" \
  --output "$RUN/independent-verification.json"
```

This command chain exercises the retained smoke's Scene Check, Broker/Expert,
Frozen Judge, **offline state playback** and HDF5/readback. It is not the Phase 3
block-grasp experiment, action-driven dynamics replay, or online RGB capture.
Only the actual run's receipts establish a pass. Strong bwrap remains the default;
PRoot requires separate explicit authorization, never automatic fallback.

- **Action replay:** a fresh physics host reapplies recorded applied controls;
  [native action replay](docs/reference/native-action-replay.md) is a Python API,
  not a `reproduction.py` subcommand.
- **Offline state playback:** the renderer writes recorded states without physics
  steps. Native terminal capture preserves a separate final PNG and tail-action
  mapping; it does not prove dynamics equivalence.
- **Online RGB:** an opt-in native `online_capture` configuration captures from
  the advancing host's state callback; it has a separate exporter and schema.
  The reproduction smoke above does not enable it.

The current integration's projection check only checks whether geometry is out of
frame. **VLA cropping and automatic occlusion filtering are not implemented.**
Camera/image alignment does not certify task visibility, pixel calibration, Isaac
RTX readiness or real-world usefulness. See the [entry guide](docs/research/iteration-03/README.md)
for export commands, effective camera configuration and pending verification scope.

## Quick Check

- [ ] **Core:** Run `datafarm doctor --profile core`. For development checks, run
  `make lint audit` and `make test`. Do not count skipped tests as passes.
- [ ] **Selected backend:** Run one small check on the deployment target. For native MuJoCo,
  install the extra and run `python -m pytest -q tests/test_native_mujoco_migration.py`.
  Record Isaac/Newton physics, actual camera frames and HDF5 export as separate results.
- [ ] **Agent CLI and isolation:** If the selected workflow needs a model, check the installed
  CLI, its approved login/provider, and actual tool execution on a harmless fixture. A
  `codex --version`, successful login, or a model reply alone does not establish tool readiness.
  Use the workflow's normal `bwrap` checks first. If mount namespaces are unavailable, record
  that as a failed sandbox check; do not silently switch off isolation.
- [ ] **PRoot compatibility (only if bwrap is unavailable and the deployment permits it):**
  In an already isolated, non-root Linux environment, use a disposable rootfs with the CLI
  installed and ptrace permitted. Run the repository's explicit
  [PRoot launcher](docs/reference/proot-runtime.md) preflight, then launch Codex or another
  installed agent CLI for a version/help smoke check. Set `PROOT_BIN` and `ROOTFS` to approved
  deployment-local paths. The example assumes the guest rootfs contains `/bin/true`, the CLI,
  its runtime libraries, a writable guest home and a `/tmp` directory.

  ```bash
  run_with_proot() {
    python -m datafarm.entry.proot_cli \
      --proot "${PROOT_BIN:?set PROOT_BIN}" --rootfs "${ROOTFS:?set ROOTFS}" \
      --cwd /tmp --timeout 60 --acknowledge-weak-isolation "$@"
  }

  run_with_proot --check
  run_with_proot -- codex --version
  run_with_proot -- codex exec --help
  # For another installed agent, use its equivalent CLI check, e.g.:
  # run_with_proot -- claude --version
  ```

  PRoot translates paths; it does not enforce read-only binds, network or PID isolation.
  Keep host credentials, hidden Judge code and evaluation seeds out of the guest. A CLI launch
  does not prove that the agent's native tool sandbox works under PRoot. If tool execution still
  fails its sandbox check, move the task to a supported isolated host/VM or an approved agent
  runner; do not disable permissions to make the check pass. Record PRoot as a compatibility
  result, not production sandbox or end-to-end acceptance.
- [ ] **One episode:** Confirm the expected scene and backend, a Judge verdict where required,
  and that the downstream loader can read one episode. For image-based consumers, inspect
  actual camera frames and verify frame-to-action alignment. No camera frames means the
  visual check is still open.

## Repository layout

```text
.agents/skills/        skills the agents load (orchestration, grounding, expert authoring, rendering, delivery, ...)
prompts/               role instructions, runtime instructions, session messages and render templates
docs/                  quickstart, deployment, architecture and one reference note per component
src/datafarm/
  kernel/              shared kernel: I/O helpers, artifacts, schema, store, file binding and source locks
  grounding/           grounding ledger: labelled physical quantities
  task/                task contract checks, review-independence proof, white delivery
  expert/              sandboxed expert development, hidden judge and held-out seeds
  simulation/          simulator qualification, joint-margin audit, randomization plans
  render/              render contract, rendered-delivery check, spec-driven render verifier (render/verify)
  ledger/              run ledger
  training/            admission certificates, launch, dataset and action-mode contracts
  evolution/           capability evolution store and controller
  cap/                 CaP skill search and library
  orchestration/       task driver, agent runtime and sessions, phases, progress, cost ledger, batch supervisor
  adapters/            outer technology: agent CLIs by vendor (claude_code, codex/) and call log, OS sandbox, subprocess wrappers,
                       H3 and Seedance renderers, SAPIEN replay and USDCraft, openpi launcher, LeRobot import
  entry/               composition roots: datafarm command, doctor, expert-harness and run-ledger commands
  instructions.py      role context compiler
  config.py            environment/runtime path bindings
  batch_protocol.py    contract between the batch supervisor and its tasks
                       (dependency rules: docs/architecture.md, enforced by `make lint`)
tools/                 thin CLIs: pipeline_agent.py, pipeline_phases.py, pipeline_evolve.py, build_usd_asset.py (USDCraft), expert_harness.py, datafarm_runs.py,
                       supervise_batch.py, verify_render.py, launch_pi05_training.py, ...
configs/               general policy files, render recipes and one template per config folder; see configs/README.md
vendor/                openpi trainer (Apache-2.0) and the VideoX-Fun patch
examples/              runtime and budget examples, metered driver example, USDCraft example
evaluations/           frozen evaluations
tests/                 CPU test suite
```

## Documentation

| Read this | For |
|---|---|
| [docs/README.md](docs/README.md) | Index of all documentation |
| [Phase 3 entry guide](docs/research/iteration-03/README.md) | Grasp reliability, replay/capture/export boundaries and portable smoke reproduction |
| [Reproduction infrastructure](docs/reproduction/00-summary.md) | Runtime/resource prerequisites, restore, native smoke and independent verification |
| [Fork quickstart](#quickstart), [docs/troubleshooting.md](docs/troubleshooting.md) | Current task entry points and runtime troubleshooting |
| [docs/quickstart.md](docs/quickstart.md) | Legacy calibration-episode orchestration reference; not the fork quickstart |
| [docs/deployment.md](docs/deployment.md) | Runtime bindings and the external components the code expects |
| [docs/architecture.md](docs/architecture.md) | How the stages, records and runtimes fit together |
| [docs/reference/](docs/README.md#reference) | One note per component: guarantees, data model, entry points, configuration, failure behaviour, limitations |
| [docs/development.md](docs/development.md) | Rules for changing this code |
| [AGENTS.md](AGENTS.md), [prompts/instructions/](prompts/instructions) | Instructions for the coding agent that operates the farm |

## Limitations

The CPU tests show that the software behaves as specified. They do not show that a new task
will succeed physically or visually; that takes a real run and independent review. Each feature
note lists what its component does not guarantee, for example:

- processes running as the same user are not a security boundary;
- the shipped simulator-qualification evaluators cover cloth only, and a task's probe runner is task code;
- native state playback, online RGB capture and action replay are separate paths; alignment is not visibility or dynamics acceptance;
- projection checks only out-of-frame geometry; VLA cropping and automatic occlusion filtering are not implemented;
- PRoot compatibility does not establish agent isolation or Judge secrecy.

## Citation

```bibtex
@misc{datafarm2026,
  title  = {PyRUA-DataFarm: LLM Agent as a Cost-Efficient Teleoperator for Real-Ready Robot Data},
  author = {Zhang, Kewei and Ma, Juncheng and Lv, Guodong and Wang, Duomin and Ruan, Feixiang and Si, Ruiyang and
            Zhang, Chuanrui and Chen, Yuxuan and Chen, Hao and Liu, Yichen and Zhang, Yintianrun and Deng, Yufan and
            Xie, Enze and Zhou, Daquan},
  year   = {2026},
  eprint = {2611.05320},
  archivePrefix = {arXiv},
  url    = {https://arxiv.org/abs/2611.05320}
}
```

## License and acknowledgements

DataFarm is released under the [MIT License](LICENSE). Code derived from third-party projects
keeps its upstream license; see [NOTICE.md](NOTICE.md).

DataFarm builds on [openpi](https://github.com/Physical-Intelligence/openpi),
[VideoX-Fun](https://github.com/aigc-apps/VideoX-Fun), RoboTwin 2.0, SAPIEN, Isaac Sim,
MiniMax-H3, Seedance and USDCraft. We thank their authors.
