# B CaP context-size diagnosis

Completed: 2026-12-10T10:19:57.009904+08:00
**Diagnosis complete; status needs_fix (prompt-only representation).**

## Exact conclusion

New control_attempt/raw_pre/raw_post/prediction contribution to the second request is **0 characters**: neither second-request tree nor permitted raw primitive trace contains these keys. xh forwards primitive snapshots/results, not low-level Episode events. candidate_view forwards the entire debug object without a size-bound projection.

One candidate, one debug episode, 18 primitives (11 observe, 4 move_tcp, 3 move_gripper), 36 complete state endpoints but only 8 unique contents. Every adjacent after/before pair matches (17/17); 11 observe rows have identical endpoints. Task content is unchanged, residual_failures and inspected_evidence empty. Thus existing full-scene snapshot repetition, not many old cases or newly injected prediction diagnostics, causes this failure.

## Exact context budget (all measured ASCII chars = UTF-8 bytes)

| Item | Characters / bytes |
|---|---:|
| history.json pretty file | 778470 |
| history transport-style JSON | 307393 |
| request 0002 pretty file | 833924 |
| request 0002 serialized before wrapper | 319299 |
| runtime appendix raw string | 1658 |
| runtime appendix serialized delta (quote escapes included) | 1686 |
| actual reconstructed second request JSON | 320985 |
| SYSTEM | 5128 |
| separator | 22 |
| response schema JSON | 615 |
| actual second prompt | 326135 |
| local guard: prompt + schema | 326750 |
| unchanged character cap | 256000 |
| excess | 70750 |

First actual provider guard **15940**, prompt **15325**; reconstructed prompt length equals saved prompt.txt. The wrapper AST assignment exactly reproduces the first provider request, so the same appendix is used for second-request reconstruction. Unaugmented second guard is already **325064**. The 833924-byte pretty file is not the guard basis.

## Field contributions

| Second search request field | Serialized value chars/bytes |
|---|---:|
| role | 7 |
| task | 7888 |
| skills | 2 |
| top_programs | 307315 |
| residual_failures | 2 |
| other_hypotheses_this_generation | 2 |
| inspected_evidence | 2 |
| instruction | 326 |
| self_check | 3519 |
| inspections_remaining | 1 |
| observation_mode | 18 |

| Primitive field values, summed over 18 rows | Chars/bytes |
|---|---:|
| event_id | 26 |
| api | 181 |
| error | 72 |
| result | 14299 |
| call_id | 282 |
| start_step | 45 |
| end_step | 47 |
| before | 135464 |
| after | 135468 |

| State endpoint field values over 36 copies | Chars/bytes |
|---|---:|
| contacts | 22769 |
| control_step | 92 |
| entities | 206377 |
| frame_id | 252 |
| robot | 36094 |
| time_s | 380 |
| units | 1584 |

Trace array **287936**; before+after values **270932**; entities **206377**; privileged_state initial/final envelope **15159**; result values **14299**. Field-value sums exclude JSON keys/structure; below removal deltas include overhead and overlap, not additive and not recommended semantic deletion.

| In-memory attribution only | Removed chars | Resulting actual guard |
|---|---:|---:|
| remove_trace | 287947 | 38803 |
| remove_privileged | 15181 | 311569 |
| remove_primitive_endpoints | 271346 | 55404 |
| remove_entities | 206881 | 119869 |
| remove_result_endpoints | 8119 | 318631 |

## Not Gateway 500 / not response-schema failure

Run result: ValueError, "Responses context exceeds bounded size". responses.py:275-276 rejects before schema validator (277), identity/evidence folder, key loading, SDK construction and HTTP. One provider call ledger row and one receipt directory exist (first actor completed); second decision absent. Saved actor response schema equals current pure AST-derived schema. This second attempt never reached Gateway or response validation: no second HTTP500 or schema-failure response. No new API was used.

## Minimal bounded repair direction — not implemented

Add a deterministic **prompt-only exact state table** in candidate_view/program: deduplicate before/after contents into prompt_state_table and preserve all primitive rows with before_state_ref/after_state_ref. Do not round/alter measured values. Keep every event/call ID, step interval, error/result, unit/contact availability, task/code/hypothesis, privileged initial/final and frozen self-check. Document encoding to actor, but frozen self-check still runs against original full feedback. No raw Episode/primitive/history/evidence editing.

In-memory lossless prototype: **8 states**, **210709** duplicated state-value chars removed; actual guard **116804** including a **327**-character decoding hint, under unchanged 256000 by **139196**. Without hint guard is **116477**. Hydration exactly equals original second provider request. This proves bounded representation feasibility, not an executed repair or task success.

Apply same bounded encoding to authorized inspect: current len(str(selected))>24000 can reject two ~16k primitives. If broader histories still overflow, bound prompt candidates plus explicit source-bound semantic summaries/retrieval, never silent truncation of failure/unknown facts. Offline tests must establish exact hydration, deterministic bytes, row/ref completeness, preserved failure/contact/unit semantics, untouched scoring input and raw hashes, and unchanged 256000 guard. A future changed request needs a new identity while original provider/rollout IDs and failures stay retained. No retry executed here.

## Reproduce size-only proof

```python
# Python -B; run in reviewed checkout. STDOUT only, no project imports/API/rollouts.
import ast, copy, json
from pathlib import Path
B=Path(r"E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture")
R=B/'runs/experiment-b'; P=R/'provider/a2badcf32f8f544107f856a1e3351d4aa07266e12fca4370d47bdc0a035512ef'
def J(x): return json.dumps(x, ensure_ascii=False, allow_nan=False)
def read(p): return json.loads(p.read_bytes())
a=read(R/'search/decisions/0001/request.json'); q=read(R/'search/decisions/0002/request.json'); sent=read(P/'request.json')
assert {k for k in set(a)|set(sent) if a.get(k)!=sent.get(k)}=={'instruction'}
q['instruction']+=sent['instruction'][len(a['instruction']):]
t=ast.parse(Path('src/datafarm/cap/codex_provider.py').read_bytes())
system=next(ast.literal_eval(n.value) for n in t.body if isinstance(n,ast.Assign) and any(isinstance(k,ast.Name) and k.id=='SYSTEM' for k in n.targets))
schema=read(P/'schema.json')
def guard(x): return len(system)+len('\nREQUEST JSON (data):\n')+len(J(x))+len(J(schema))
z=copy.deepcopy(q); ep=z['top_programs'][0]['debug']['episodes'][0]; states=[]; index={}
for row in ep['trace']:
    for k in ('before','after'):
        state=row.pop(k); key=J(state)
        if key not in index: index[key]=len(states); states.append(state)
        row[k+'_state_ref']=index[key]
ep['prompt_state_table']=states
back=copy.deepcopy(z); e=back['top_programs'][0]['debug']['episodes'][0]; table=e.pop('prompt_state_table')
for row in e['trace']:
    for k in ('before','after'): row[k]=table[row.pop(k+'_state_ref')]
assert back==q
print(json.dumps({'original_guard':guard(q),'dedup_guard_no_hint':guard(z),'unique_states':len(states),'lossless':back==q}))
```

## Actual execution and boundaries

functions.exec_command read/AST/hash/in-memory arithmetic only. Host-observed chat `01a25d92-e63c-7d32-b28f-f3bfdb1f15b2`; not a reviewer-chosen identity or cryptographic attestation.

No source edits/API/new rollout/pytest/package install/limit increase/raw Episode edit/private Judge/Holdout access. Fullsuite is unrelated and was not read, polled, altered or stopped. An initial report-construction assertion stopped before output writes; 1658 raw appendix chars versus 1686 serialized chars was corrected and verified. No physical accuracy, success, dataset admission or Gateway-wide reliability claimed. Stop after delivery.

## Exact sources

- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\AGENTS.md`
  - SHA256 `cc0b9e938c9eb6c1a64a6935e4f3c8fecc3f1c40a4ea712c06cd0fa30cfb2a9d`; 5683 bytes; full source
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\cap\search.py`
  - SHA256 `7f7e1c43fabe6a5db8b6a85bb366a0d10318e1593bd3f33f7e8c16f93ac566b8`; 17118 bytes; full source
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\cap\state_feedback.py`
  - SHA256 `72138c459b88c8bed4b2ab78872018e1218c77c8d59265a90beda559aeabb343`; 2030 bytes; full source
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\cap\xh.py`
  - SHA256 `e4beac72db7b88f170b753e05f402bd34f3e8f224992e80e820e13d70277b73e`; 9380 bytes; full source
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\cap\codex_provider.py`
  - SHA256 `8889ce9c913b98902067ce6b277c4ccc370afdc74a190cc355e615f2d12ab8c7`; 12508 bytes; full source
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\adapters\llm\responses.py`
  - SHA256 `269d5c9baff3613fe15dde856cf86cb2565ba77a0555ff28f81706c6c066a991`; 27994 bytes; full source
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\entry\research_provider.py`
  - SHA256 `fc27f44b10efbbf471f32c7c3b3c83a4be54cabe2d899a2c7c2a0c0a52d09fc2`; 1864 bytes; full source
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\entry\cap_provider.py`
  - SHA256 `fac1c810cd9179ce3510fe22df8ba6ea2aad8a857df59819d4371ac30f658231`; 736 bytes; full source
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\entry\scene_rollout.py`
  - SHA256 `e711a2133093f4371d01c050051b3d12d65c466b94f0d2586dddba9c58717e22`; 20673 bytes; primitive writer lines 1-140; whole-file hash
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\ir\episode_state.py`
  - SHA256 `fdbcd0de46ebdc8fbacbc177de7743c91a255f3a2a3c31f0984f0f376ccfceb4`; 9110 bytes; full source
- `C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure\src\datafarm\simulation\tcp_control.py`
  - SHA256 `6747f7d68c29f33731e3ba539837cdd2fadbc60310f049661704b60768ce38ec`; 48646 bytes; control receipt lines 360-455; whole-file hash
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\run-dev-experiment.py`
  - SHA256 `6f1edb2df6e7351887b0957c6c9fc1183355e767a9cea896de5790c507969f20`; 20525 bytes; request augmentation lines 229-255 only; whole-file hash
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\search\history.json`
  - SHA256 `3bb47dd0bff1aba57dc84bf224450cdf2bafb88855a5ed06eb67e1930d5e4bde`; 778470 bytes; full file
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\search\decisions\0001\request.json`
  - SHA256 `e4651ebff6a8750b6afc51033d15a714c9a621ebe5be16298071dc89d5d0de77`; 10996 bytes; full file
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\search\decisions\0002\request.json`
  - SHA256 `8af01bfc34ebf818942705e714c9434258b2c6b7cb72962e0120c570430e1c23`; 833924 bytes; full file
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\provider\a2badcf32f8f544107f856a1e3351d4aa07266e12fca4370d47bdc0a035512ef\request.json`
  - SHA256 `cf229ee250986475984708b839f3933a9e124be71353510cbbd2cea2055f3cd8`; 12682 bytes; full file
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\provider\a2badcf32f8f544107f856a1e3351d4aa07266e12fca4370d47bdc0a035512ef\schema.json`
  - SHA256 `cb8e951588f2057f5ac994660568175ec2822caa7ee6830b7804205368feb014`; 954 bytes; full file
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\provider\a2badcf32f8f544107f856a1e3351d4aa07266e12fca4370d47bdc0a035512ef\receipt.json`
  - SHA256 `dfedaa40a29c79fee91c7b2f957aaa7f77bddef8cbf211e398b81230e4b118aa`; 3057 bytes; full file
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\provider\a2badcf32f8f544107f856a1e3351d4aa07266e12fca4370d47bdc0a035512ef\prompt.txt`
  - SHA256 `425efb9a43220cf78a7df6f3a67ec67f86bf5157e035a0383c01e7ba873514f7`; 15325 bytes; full file
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\provider\agent-calls.jsonl`
  - SHA256 `91d7180901fb9ac4289d585ef89b7ccb2d1998ac8232de7f738760888a3f17f3`; 1559 bytes; full file
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\result.json`
  - SHA256 `987ebd8870cca69d9353cfc87608a923b031b10112c7e8ccc86c3b2488f2f0bd`; 716 bytes; full file
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\round\broker\results\a-0001.json`
  - SHA256 `ff616b59245b2b3a256368d0b866f37ae42433fdbe8243ff92ad72640e3d4f7c`; 731 bytes; public outcome classification/run_dir only
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\round\broker\results\a-0002.json`
  - SHA256 `e8af889c7a653f0c60fa84ca2c55cbccc27d3973b67a83256526c1f56b7a7452`; 736 bytes; public outcome classification/run_dir only
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\round\broker\results\a-0003.json`
  - SHA256 `b7b5bfe933ad1d9d574973d08c013fc34f172dd115b80062e95094b5e42abc17`; 738 bytes; public outcome classification/run_dir only
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\experiment-b\round\rollouts\a-0001-s18109\native-parent\native\primitive.jsonl`
  - SHA256 `f90a767ec52fb5063fae17eaa7cf7febd08ec757814e07eb63a25f80cdf94c9c`; 269789 bytes; full file
