# E2E runner: lab30 check (2026-12-02)

Code under test: branch `feat/e2e-runner` at `cd6403e`, synced as an archive to
`lab30:/opt/data/private/isaaclab/e2e-runner-20261202/repo`. Host: lab30
(`10.1.3.100:20100`), Python 3.12.16. This is a fake-stage smoke of the runner
engine, not a one-sentence or GPU acceptance run.

## CPU checks

- Targeted pytest on lab30 (final commit): 71 passed, including the
  process-group timeout test (`test_timeout_kills_the_stage_process_group`),
  plus the PR 1 normalizer/capabilities/factory/gate and request tests.
- `make lint`: 7/7 import contracts kept; `make audit`: 0 errors.
- Full suite on lab30 (commit `91c29ad`): 1226 passed, 6 failed, 16 skipped,
  143 subtests, 413 s. All six failures are `test_h3_*` video tests because the
  server ffmpeg rejects `-fps_mode`; they are in the upstream-only H3 path. The
  later id/cwd and process-group changes are covered by the targeted tests after
  `cd6403e`.

## Runner smoke on lab30

Config: three fake stages writing `one.txt`, `two.txt`, `three.txt`; stage `two`
reads `one.txt`. Stage commands use `/usr/bin/python3` and `E2E_WORK`; no LLM,
Isaac or real pipeline entry is invoked.

| Run | Exit | `result` | Stage statuses |
|---|---|---|---|
| `--dry-run` | 0 | plan written | all `would_skip=false` |
| `--stop-after two` | 0 | `stopped` | ok / ok / stopped |
| full run | 0 | `completed` | skipped / skipped / ok |
| rerun | 0 | `completed` | skipped / skipped / skipped |
| `--force` | 0 | `completed` | ok / ok / ok |

`e2e-run.json` records each stage identity, command, exit code, logs and output
hashes; `stages/<id>/identity.json` is only written after every declared output
exists and is hashed. No task success or admission is claimed.

## Limits

- Fake stages only; the runner's real stage table is configured in PR 3.
- No LLM, Isaac GPU, Judge or render stage was executed here.
- Stage timeouts kill the whole stage process group (CPU test: a long-lived child
  is gone after the stage fails with `timeout`), but the smoke does not exercise a
  real Isaac worker.
- The full one-sentence green acceptance run remains PR 3.
