#!/usr/bin/env python3
"""并行批跑场景生成：每句话一个独立 WORK，依次 `request_draft` → `scene_author`，最后写汇总。

    python tools/scene_batch.py --sentences sentences.txt --out BATCH --jobs 10 --gpu-slots 4 \\
        --request-llm-config request-llm.json -- <scene_author 的其余参数（不含 --request/--work）>

`sentences.txt` 每行一句（空行和 `#` 开头的行跳过）。第 i 句写到 `BATCH/sNN/`：`request.yaml`、
`request.draft.json`、`scene/`（scene_author 的 WORK）、`request.log`、`scene.log`。已有 `request.yaml` 时不重新起草，
已接受的 scene 由 scene_author 自己续跑（不起新会话）。
GPU 子进程（check、出图）由 `--gpu-slots` 个文件锁限流（`DATAFARM_GPU_SLOTS[_DIR]`，见 `scene_author_cli.gpu_slot`）；
agent 会话与 prepare 不限流。汇总写在 `BATCH/summary.json`。退出码：0 全部接受，1 有未接受的，2 用法错误。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sentences(path: Path) -> list[str]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def run_one(index: int, sentence: str, *, out: Path, llm_config: Path, author_args: list[str],
            env: dict[str, str]) -> dict:
    work = out / f"s{index:02d}"
    work.mkdir(parents=True, exist_ok=True)
    row = {"index": index, "sentence": sentence, "work": work.name, "request": None, "scene": None,
           "accepted": False, "rounds": None, "stop_reason": None, "wall_s": None}
    started = time.time()
    request = work / "request.yaml"
    if not request.exists():
        with open(work / "request.log", "w", encoding="utf-8") as log:
            code = subprocess.run([sys.executable, str(ROOT / "tools" / "request_draft.py"), sentence,
                                   "--config", str(llm_config), "--out", str(request)],
                                  stdout=log, stderr=subprocess.STDOUT, env=env).returncode
        if code != 0:
            row.update(request=f"request_draft exit {code}", wall_s=round(time.time() - started, 1))
            return row
    row["request"] = "ok"
    with open(work / "scene.log", "w", encoding="utf-8") as log:
        code = subprocess.run([sys.executable, str(ROOT / "tools" / "scene_author.py"), "--request", str(request),
                               "--work", str(work / "scene"), *author_args],
                              stdout=log, stderr=subprocess.STDOUT, env=env).returncode
    row["scene"] = f"exit {code}"
    report = work / "scene" / "scene-authoring-report.json"
    if report.is_file():
        data = json.loads(report.read_text(encoding="utf-8"))
        row.update(accepted=bool(data["accepted"]), rounds=data["rounds"], stop_reason=data["stop_reason"])
    row["wall_s"] = round(time.time() - started, 1)
    print(json.dumps(row, ensure_ascii=False), flush=True)
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sentences", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--gpu-slots", type=int, default=4)
    parser.add_argument("--request-llm-config", type=Path, required=True)
    parser.add_argument("author_args", nargs=argparse.REMAINDER,
                        help="after --: scene_author arguments except --request/--work")
    args = parser.parse_args(argv)
    author_args = args.author_args[1:] if args.author_args[:1] == ["--"] else args.author_args
    if any(flag in author_args for flag in ("--request", "--work")) or args.jobs < 1 or args.gpu_slots < 1:
        parser.error("pass --jobs/--gpu-slots >= 1 and leave --request/--work to the batch")
    items = sentences(args.sentences)
    if not items:
        parser.error(f"{args.sentences} has no sentences")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DATAFARM_GPU_SLOTS_DIR": str(out / ".gpu-slots"),
           "DATAFARM_GPU_SLOTS": str(args.gpu_slots)}
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(lambda pair: run_one(pair[0], pair[1], out=out, llm_config=args.request_llm_config,
                                                  author_args=author_args, env=env),
                             enumerate(items, start=1)))
    summary = {"schema": "datafarm.scene-batch/1", "jobs": args.jobs, "gpu_slots": args.gpu_slots,
               "wall_s": round(time.time() - started, 1), "accepted": sum(r["accepted"] for r in rows),
               "total": len(rows), "runs": rows}
    (out / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("accepted", "total", "wall_s")}), flush=True)
    return 0 if summary["accepted"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
