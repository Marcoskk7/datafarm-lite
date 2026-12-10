# Iteration03 — CI final20

**PASS for code commit `c01090ba95470bb58da77d2e11fe3159cf1eb582`.** This is software validation, not physical or visual certification.

- Actual remote run [48522582840](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48522582840), job149068889553: completed/success.
- Full pytest: **2295 passed, 35 skipped, 161 subtests passed**, zero failures;454.86s. CI Python3.11; explicitly installed and verified MuJoCo3.12.0. Skips remain recorded; not every backend/optional integration is exercised.
- CI standing rules:11rules/0violations. Instruction audit:824files/54embeddedprompts/8roles/0errors.
- Local WSL softwaregates19: all three exit0;11rules/0violations, importlinter7contracts kept/0broken,835files/54prompts/8roles/0errors. Different file counts reflect local untracked report files, not a test denominator.
- Old CI48520434770:27failed/2218passed/85skipped/161subtests, missing MuJoCo; retained. Minimal fix`c01090b` installs pinned native dependency and exact-version preflight; no test skipping/gate relaxation.
- Local fullCPU18 remains **INCOMPLETE_TIMEOUT** at1800.1656s,1385completedpassnodes/0recordedassertionfailures/~59%, not a full pass. Observed Windows/WSL9P source-snapshot I/O blocking is a separate infrastructure limitation; do not attribute it to the simulator/LLM or erase earlierCPU06/11 results.

Actual log:`/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical/logs/iteration03-ci-job-149068889553.log`; SHA256`47879b22a4e2489ddc7a71ba9c8ed22a50fcc4eedf1933da12c97a5248c977c6`. Provider status and structured results:`manifests/iteration03-ci-completed-19-provider.json`,`manifests/iteration03-ci-final-20.json`.

Later documentation-only delivery commits must be identified separately from this validated code SHA; do not relabel this run as testing a different commit. No PR, Holdout, API, physics or export was launched by this finalization. All task outputs are simulation-synthetic, not real-ready.
