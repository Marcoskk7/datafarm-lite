# Parallel scene batch, real-machine run (lab30, 2026-12-08)

`tools/scene_batch.py` with 10 sentences (`sentences.txt`), `--jobs 10 --gpu-slots 4`, Codex agent (gpt-6.1-sol),
visual gate on, `--max-rounds 5`. Run directory on lab30:
`/opt/data/private/isaaclab/e2e-block-stack-20261202/batch-1208`. Full per-run rows are in `summary.json`.

Result: 6 of 10 accepted. The whole batch took 81 min, set by the slowest run (s07); 5 of the accepted runs
finished within 20 min.

| # | Sentence (short) | Result | Rounds | Wall | Round-1 failure |
|---|---|---|---|---|---|
| s01 | five blocks on a table | accepted | 1 | 19 min | none |
| s02 | five NVIDIA cubes on a table | accepted* | 2 | 10 min | reach 3.5 cm short |
| s03 | red block on blue block | accepted | 2 | 19 min | reach 1.4 cm short |
| s04 | red block into the bowl | request draft invalid | - | - | bowl role vs `in` |
| s05 | plate on table, cube on plate | request draft invalid | - | - | plate role vs `on` |
| s06 | three blocks into the tray | not accepted | 5 | 44 min | jointless tray as receptacle, then articulated trays crash check |
| s07 | cube from floor onto table | accepted | 2 | 81 min | reach 0.8 cm short; round 1 prepare fetched a new table (about 70 min) |
| s08 | red block on NVIDIA cube | not accepted | 5 | 16 min | 404 table on mirror, then `misc_cube_3in_a01` joint crashes check |
| s09 | blue box left to right | accepted | 2 | 9 min | mirror 429 on fetch |
| s10 | cube onto big plate next to a bowl | accepted | 2 | 13 min | reach 2.4/3.0 cm short |

\* s02 is accepted but not faithful to the sentence: the request draft dropped "NVIDIA" (`category: cube`,
task "create a scene with five cubes on a table"), so the agent used `primitives_block_a01`. The scene gates
cannot catch this because the request no longer mentions NVIDIA. This is a request-drafting issue.

Visual gate: every accepted run passed it on the first review. The gateway returned `http_599` on 2 of 8
visual calls (s01, s07); the retry succeeded both times. No scene was rejected visually in this batch.

Pitfalls found here are recorded in `.agents/skills/scene-author-known-failures/SKILL.md` (SA-1 to SA-4),
which is now loaded for the `scene-author` role.

Screenshots: `s01-*.png` (five blocks), `s02-*.png` (five cubes; see the note above).
