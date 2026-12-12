"""由 coding agent 编写 `scene-layout.json`，主机用确定性闸门逐轮判定（见 docs/reference/scene-generation-spec.md）。

每一轮：拼 prompt（角色指令 + request + 上一轮诊断）→ 运行 agent → 读 `workspace/scene-layout.json`
→ 资产集合变化时由主机 prepare → 薄符合性检查 + `run_plan` → 物理 check → 视觉闸门 → 追加一条 attempt 记录。
接受与否只由主机判定：符合性 `ok`、`plan.ok`、`check.ok`、`visual.ok`。agent 的自述不参与。

本模块是纯业务逻辑：agent 会话、资产 prepare、机器人描述符、物理 check、视觉闸门都由调用方注入
（`entry/scene_author_cli.py` 把它们接到 agent harness、`tools/scene_assemble.py prepare/check`、
`tools/scene_snapshot.py` 和多模态模型上）。
"""
from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from datafarm.instructions import repository_root
from datafarm.ir.common import IRError
from datafarm.kernel.io import append_jsonl, atomic_write_bytes, atomic_write_json, sha256_bytes, sha256_json, utc_now
from datafarm.request.schema import load_request
from datafarm.scene import layout as scene_layout
from datafarm.scene import planning
from datafarm.scene.conformance import check_conformance
from datafarm.scene.visual import VisualError, VisualResult

REPORT_SCHEMA = "datafarm.scene-authoring-report/1"
ATTEMPT_SCHEMA = "datafarm.scene-authoring-attempt/1"
LAYOUT_FILE = "scene-layout.json"
REPORT_FILE = "scene-authoring-report.json"
ATTEMPTS_FILE = "attempts.jsonl"
# SimReady 缓存目录名语法（与 adapters.assets.simready.ASSET_NAME 相同，测试核对两者一致；scene 层不能 import adapters）。
SIMREADY_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
HOST_DIR = "host"
HOST_FILES = ("asset-records.json", "plan.json", "last-attempt.json")
VIEWS_DIR = "views"
NOT_VERIFIED = ("reachability is kinematic only: no collision-aware planning and no grasp feasibility",)


class PrepareError(RuntimeError):
    """主机侧 prepare（拉取 + AssetRecord）失败；作为诊断回给 agent，不终止循环。"""


class CheckError(RuntimeError):
    """`tools/scene_assemble.py check` 没能产出证据（超时、解释器缺失、崩溃）；作为诊断回给 agent。"""


@dataclass(frozen=True)
class CheckResult:
    """一次物理闸门的结果；`summary` 是 `check.json` 的机器摘要，`diagnostics` 是逐行问题描述。"""

    ran: bool
    ok: bool
    exit_code: int | None
    summary: Mapping[str, Any]
    diagnostics: tuple[str, ...] = ()
    path: Path | None = None
    error: str | None = None


@dataclass(frozen=True)
class AgentTurn:
    """一轮 agent 会话的摘要。`status` 取 `datafarm.agent-call/1` 的状态；`fatal` 非空时停止循环。"""

    status: str
    call_ids: tuple[str, ...] = ()
    fatal: str | None = None


@dataclass(frozen=True)
class AuthoringResult:
    accepted: bool
    layout_path: Path | None
    report_path: Path
    report: dict[str, Any]


RunAgent = Callable[[int, str, Path], AgentTurn]
PrepareAssets = Callable[[Path, Path], Mapping[str, Mapping[str, Any]]]
LoadDescriptor = Callable[[Mapping[str, Any], Mapping[str, Mapping[str, Any]]], Mapping[str, Any]]
RunCheck = Callable[[Path, Path], CheckResult]
RunVisual = Callable[[Path, Path, Path], VisualResult]


def author_request_view(request_bytes: bytes) -> str:
    """作者可见的请求文本：去掉 `seeds.holdout`，其余字段原样保留。"""
    document = yaml.safe_load(request_bytes.decode("utf-8"))
    seeds = document.get("seeds") if isinstance(document, dict) else None
    if isinstance(seeds, dict):
        document = {**document, "seeds": {k: v for k, v in seeds.items() if k != "holdout"}}
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True)


def asset_set_key(layout: Mapping[str, Any]) -> str:
    """prepare 的输入摘要：`assets[]` 中 prepare 读取的字段 + 机器人 `asset_id`/`package_asset`/`mount_style`
    （`tools/scene_assemble.py` 按 mount_style 生成不同的包装件与安装标定）。

    布局形状不对（缺 `assets`/`robot` 或字段）时抛 `ValueError`，调用方把它当诊断。
    """
    assets = layout.get("assets")
    robot = layout.get("robot")
    if not isinstance(assets, list) or not all(isinstance(a, Mapping) for a in assets):
        raise ValueError("layout 'assets' must be a list of objects")
    if not isinstance(robot, Mapping):
        raise ValueError("layout 'robot' must be an object")
    entries = []
    for index, asset in enumerate(assets):
        missing = [key for key in ("asset_id", "role", "simready", "body") if not isinstance(asset.get(key), str)]
        if missing:
            raise ValueError(f"assets[{index}] is missing string fields {missing}")
        if not SIMREADY_NAME.fullmatch(asset["simready"]):
            # 主机在沙箱外解析 cache / simready；只接受 fetcher 的资产名语法，拒绝绝对路径与 `..`。
            raise ValueError(f"assets[{index}].simready {asset['simready']!r} is not a SimReady asset name")
        entries.append({key: asset.get(key) for key in ("asset_id", "role", "simready", "body", "anchor_body")})
    scene_layout.validate_assets(layout)
    for key in ("asset_id", "package_asset"):
        if not isinstance(robot.get(key), str):
            raise ValueError(f"layout robot.{key} must be a string")
    return sha256_json({"assets": sorted(entries, key=lambda e: e["asset_id"]),
                        "robot": {"asset_id": robot["asset_id"], "package_asset": robot["package_asset"],
                                  "mount_style": robot.get("mount_style")}})


def _read_layout(path: Path) -> tuple[bytes | None, dict[str, Any] | None, list[str]]:
    """读 agent 写的布局；缺失、非 JSON、非对象、schema 不对都是诊断，不抛异常。"""
    if not path.is_file():
        return None, None, [f"{LAYOUT_FILE} was not found in the workspace; write the layout there"]
    raw = path.read_bytes()
    try:
        document = json.loads(raw)
    except (UnicodeDecodeError, ValueError) as exc:
        return raw, None, [f"{LAYOUT_FILE} is not valid JSON: {exc}"]
    if not isinstance(document, dict):
        return raw, None, [f"{LAYOUT_FILE} must be a JSON object"]
    if document.get("schema") != scene_layout.LAYOUT_SCHEMA:
        return raw, None, [f"{LAYOUT_FILE} schema must be {scene_layout.LAYOUT_SCHEMA!r}, "
                           f"got {document.get('schema')!r}"]
    return raw, document, []


def _brief(value: Any) -> str:
    if value is None:
        return "?"
    return f"{float(value):g}"


def check_summary(document: Mapping[str, Any]) -> dict[str, Any]:
    """`check.json` 的机器摘要：漂移、穿透、探针、新接触对、测量关节值。"""
    settle = document.get("settle") or {}
    penetration = document.get("penetration") or {}
    probes = document.get("probes") or []
    return {
        "drift": {key: settle.get(key) for key in
                  ("max_drift_m", "max_end_speed_mps", "max_joint_drift", "max_passive_joint_drift", "stable")},
        "penetration": {"max_depth_m": penetration.get("max_depth_m"), "ok": penetration.get("ok")},
        "probes": {"ok": document.get("probes_ok"), "total": len(probes),
                   "failed": [p.get("name") for p in probes if isinstance(p, Mapping) and not p.get("ok")]},
        "new_contacts": dict(settle.get("new_contacts") or {}),
        "measured_joint_state": dict(settle.get("measured_joint_state") or {}),
    }


def check_diagnostics(document: Mapping[str, Any]) -> list[str]:
    """把 `check.json` 翻成逐行、可执行的问题描述（每行以 `check: ` 开头）；通过时返回空列表。"""
    settle = document.get("settle") or {}
    penetration = document.get("penetration") or {}
    lines: list[str] = []
    for row in document.get("forbidden_contacts", []):
        lines.append(f"check: forbidden contact {row['a']} {row['body_a']} vs {row['b']} {row['body_b']}")
    tolerance = penetration.get("tolerance_m")
    pairs = penetration.get("pairs") or {}
    reported = 0
    for key in sorted(pairs, key=lambda k: -float((pairs[k] or {}).get("depth_m") or 0.0)):
        entry = pairs[key] or {}
        depth = float(entry.get("depth_m") or 0.0)
        if tolerance is not None and depth <= float(tolerance):
            continue
        a, b = entry.get("a"), entry.get("b")
        if a is None and b is None:
            a, b = (key.split(" | ") + [None, None])[:2]
        body_a = entry.get("body_a") or ((entry.get("bodies") or [""])[0])
        body_b = entry.get("body_b") or ((entry.get("bodies") or ["", ""])[-1])
        lines.append(f"check: penetration {a} {body_a} vs {b} {body_b} depth {depth * 1000:.1f} mm > "
                     f"{float(tolerance or 0.0) * 1000:.1f} mm")
        reported += 1
    if not penetration.get("ok", True) and reported == 0:
        lines.append(f"check: penetration max depth {float(penetration.get('max_depth_m') or 0.0) * 1000:.1f} mm "
                     f"exceeds the tolerance")

    joint_lines: list[str] = []
    failed = (not settle.get("stable", True) or not penetration.get("ok", True)
              or document.get("probes_ok") is False)
    for node_id, node in (settle.get("nodes") or {}).items():
        for joint in (node or {}).get("joint_checks") or []:
            name = joint.get("name")
            drift = float(joint.get("drift_m") or 0.0)
            measured = float(joint.get("measured") or 0.0)
            if joint.get("actuated"):
                if not joint.get("ok"):
                    joint_lines.append(f"check: joint {node_id}.{name} drifted {drift:.4f} m > "
                                       f"{_brief(joint.get('tolerance_m'))} m (actuated/held)")
                continue
            limits = joint.get("limits") or [None, None]
            lower, upper = _brief(limits[0]), _brief(limits[1])
            added = joint.get("new_contacts") or {}
            moved = bool(joint.get("moved"))
            if not joint.get("within_limits"):
                joint_lines.append(f"check: passive joint {node_id}.{name} measured {measured:.4f} m outside "
                                   f"limits [{lower}, {upper}]")
            if moved and added:
                joint_lines.append(f"check: passive joint {node_id}.{name} moved {drift:.4f} m "
                                   f"(limits {lower}..{upper}, {len(added)} new contacts) - new contact pairs: "
                                   + ", ".join(sorted(added)))
            elif joint.get("ok") and moved and failed:
                joint_lines.append(f"check: passive joint {node_id}.{name} moved {drift:.4f} m "
                                   f"(limits {lower}..{upper}, 0 new contacts) - recorded as measured initial state")
    lines.extend(joint_lines)

    for probe in document.get("probes") or []:
        if not isinstance(probe, Mapping) or probe.get("ok"):
            continue
        rest = probe.get("rest_m") or [0.0, 0.0, 0.0]
        bounds = probe.get("expected_rest_z_m") or [None, None]
        z = float(rest[2]) if len(rest) > 2 else float("nan")
        if bounds[0] is not None and not (float(bounds[0]) <= z <= float(bounds[1])):
            lines.append(f"check: probe {probe.get('name')} failed: rest z {z:.2f} m outside "
                         f"[{float(bounds[0]):.2f}, {float(bounds[1]):.2f}]")
        else:
            lines.append(f"check: probe {probe.get('name')} failed: touching {probe.get('touching')} does not "
                         f"include support {probe.get('support_node')} or the body is still moving "
                         f"({probe.get('end_speed_mps')} m/s)")

    if not settle.get("stable", True) and not joint_lines:
        tolerances = settle.get("tolerances") or {}
        lines.append(f"check: settle unstable: max drift {settle.get('max_drift_m')} m "
                     f"(tolerance {tolerances.get('drift_m')}), max end speed {settle.get('max_end_speed_mps')} m/s "
                     f"(tolerance {tolerances.get('speed_mps')})")
    if document.get("probes_ok") is False and not any(line.startswith("check: probe ") for line in lines):
        lines.append("check: placement probes failed")
    return lines


def round_prompt(*, instructions: str, request_text: str, round_index: int, max_rounds: int,
                 workspace: Path, simready_command: str, previous: Mapping[str, Any] | None,
                 docs_root: Path) -> str:
    """一轮的完整 prompt。上一轮的诊断原样逐行附上；第一轮没有诊断。`docs_root` 是 IR 文档所在的仓库根。"""
    if previous is None:
        feedback = "This is the first round: there are no host diagnostics yet."
    else:
        lines = previous.get("diagnostics") or ["(no diagnostics recorded)"]
        feedback = (f"Round {previous['round']} was NOT accepted. Host diagnostics, one per line:\n"
                    + "\n".join(f"- {line}" for line in lines)
                    + f"\nYour previous file is still at {LAYOUT_FILE}; edit it to fix every line above.")
    docs = f"Repository root (the IR documents are under it): {docs_root}\n"
    return (
        f"{instructions}\n\n"
        f"--- SCENE AUTHORING ROUND {round_index} of {max_rounds} ---\n"
        f"Workspace (your working directory): {workspace}\n"
        f"{docs}"
        f"Write the layout to {workspace / LAYOUT_FILE}. The host reads only that file after you stop.\n"
        f"Search and probe SimReady assets with: {simready_command} search ... / probe ...\n"
        f"Host-written files you may read (never edit): {HOST_DIR}/asset-records.json (AssetRecords of the "
        f"last prepared asset set), {HOST_DIR}/plan.json (last plan: resolved poses, footprint, reachability), "
        f"{HOST_DIR}/last-attempt.json (last host verdict), {HOST_DIR}/{VIEWS_DIR}/*.png (rendered snapshots of the "
        f"last scene that passed check). They are absent until the host has produced them.\n"
        f"The request is also at {workspace / 'request.yaml'}.\n\n"
        f"Pose contract: {scene_layout.BASE_POSE_CONTRACT}.\n"
        f"For a surface-mounted robot prefer on + xy_m (metres) + yaw_deg (degrees); "
        f"the host derives height from the prepared mount calibration. "
        f"An explicit base_pose overrides on/xy_m/mount, so do not use it to bypass task mounting requirements.\n"
        f'Mount contract: for floor mounting use on: "floor"; for a clamp-free mount use mount_style: "tabletop". '
        f"Tabletop describes a surface mount, not a requirement to place the robot on a table. "
        f"Prepare removes C-clamp hardware and must return collision.base_mount.kind='surface'; "
        f"rerun prepare if the record still has an edge clamp. Use edge-clamp mounts only on support edges.\n\n"
        f"<request>\n{request_text}</request>\n\n"
        f"{feedback}\n"
    )


def _load_attempts(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_host_files(host: Path, *, records: Mapping[str, Any] | None, plan: Mapping[str, Any] | None,
                      attempt: Mapping[str, Any], views: Path | None) -> None:
    host.mkdir(parents=True, exist_ok=True)
    for name in HOST_FILES:
        (host / name).unlink(missing_ok=True)
    if (host / VIEWS_DIR).exists():
        shutil.rmtree(host / VIEWS_DIR)
    if views is not None and views.is_dir():
        shutil.copytree(views, host / VIEWS_DIR)
    if records is not None:
        atomic_write_json(host / "asset-records.json", dict(records))
    if plan is not None:
        atomic_write_json(host / "plan.json", dict(plan))
    atomic_write_json(host / "last-attempt.json", dict(attempt))


def author_layout(*, request_path: str | Path, work: str | Path, rules: Mapping[str, Any], instructions: str,
                  max_rounds: int, run_agent: RunAgent, prepare_assets: PrepareAssets,
                  load_descriptor: LoadDescriptor, run_check: RunCheck, run_visual: RunVisual,
                  simready_command: str = "python tools/simready.py",
                  docs_root: Path | None = None) -> AuthoringResult:
    """跑到接受或 `max_rounds` 轮为止；已有 `attempts.jsonl` 时从下一轮续跑，已接受则直接返回。

    `run_agent(round, prompt, workspace)` 运行一次 agent 会话；`prepare_assets(layout_path, prep_dir)`
    为布局的资产集合产出 AssetRecord（按 asset_id，含机器人），失败抛 `PrepareError`；
    `load_descriptor(layout, records)` 返回机器人描述符（robot-descriptor/2）；
    `run_check(layout_path, prep_dir)` 跑 Isaac Lab 物理闸门（`tools/scene_assemble.py check`），失败抛
    `CheckError`；`run_visual(layout_path, prep_dir, out_dir)` 在 check 通过后出图并评审（图写进 `out_dir`），
    失败抛 `VisualError`。接受条件是符合性 `ok`、plan `ok`、check `ok`、visual `ok`。
    `docs_root` 是 IR 文档所在的仓库根（缺省为本仓库）。
    """
    if max_rounds < 1:
        raise ValueError("max_rounds must be >= 1")
    if docs_root is None:
        docs_root = repository_root()
    request_path = Path(request_path)
    work = Path(work)
    request_bytes = request_path.read_bytes()
    request = load_request(request_path)
    # 作者只看去掉 seeds.holdout 的投影（docs/ir/request.md：holdout 不得出现在作者可见上下文里）；
    # 原始字节只用于主机侧哈希与报告。
    author_request_text = author_request_view(request_bytes)
    workspace = work / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(workspace / "request.yaml", author_request_text.encode("utf-8"))
    attempts_path = work / ATTEMPTS_FILE
    attempts = _load_attempts(attempts_path)
    request_sha256 = sha256_bytes(request_bytes)
    foreign = [a["round"] for a in attempts if a.get("request_sha256") != request_sha256]
    if foreign:
        raise ValueError(f"{attempts_path} holds rounds {foreign} for a different request; use a new --work")
    prepared: dict[str, Mapping[str, Mapping[str, Any]]] = {}
    stop_reason = "max_rounds"

    if attempts and attempts[-1]["accepted"]:
        stop_reason = "accepted"
    else:
        for round_index in range(len(attempts) + 1, max_rounds + 1):
            attempt, fatal = _run_round(
                round_index=round_index, max_rounds=max_rounds, request=request,
                request_text=author_request_text, work=work, workspace=workspace, rules=rules,
                instructions=instructions, simready_command=simready_command, docs_root=docs_root,
                previous=attempts[-1] if attempts else None, prepared=prepared, run_agent=run_agent,
                prepare_assets=prepare_assets, load_descriptor=load_descriptor, run_check=run_check,
                run_visual=run_visual)
            attempt["request_sha256"] = request_sha256
            append_jsonl(attempts_path, attempt)
            attempts.append(attempt)
            if attempt["accepted"]:
                stop_reason = "accepted"
                break
            if fatal:
                stop_reason = "agent_fatal"
                break

    accepted = bool(attempts) and attempts[-1]["accepted"]
    layout_path: Path | None = None
    if accepted:
        layout_path = work / LAYOUT_FILE
        shutil.copyfile(work / attempts[-1]["layout"]["kept"], layout_path)
    report = _report(request_path=request_path, request_bytes=request_bytes, request_id=request.request_id,
                     work=work, attempts=attempts, max_rounds=max_rounds, stop_reason=stop_reason,
                     layout_path=layout_path)
    report_path = work / REPORT_FILE
    atomic_write_json(report_path, report)
    return AuthoringResult(accepted=accepted, layout_path=layout_path, report_path=report_path, report=report)


def _run_round(*, round_index: int, max_rounds: int, request: Any, request_text: str, work: Path,
               workspace: Path, rules: Mapping[str, Any], instructions: str, simready_command: str,
               docs_root: Path, previous: Mapping[str, Any] | None,
               prepared: dict[str, Mapping[str, Mapping[str, Any]]],
               run_agent: RunAgent, prepare_assets: PrepareAssets, load_descriptor: LoadDescriptor,
               run_check: RunCheck, run_visual: RunVisual) -> tuple[dict[str, Any], str | None]:
    attempt_dir = work / "attempts" / f"{round_index:03d}"
    attempt_dir.mkdir(parents=True, exist_ok=True)
    prompt = round_prompt(instructions=instructions, request_text=request_text, round_index=round_index,
                          max_rounds=max_rounds, workspace=workspace, simready_command=simready_command,
                          previous=previous, docs_root=docs_root)
    atomic_write_bytes(attempt_dir / "prompt.txt", prompt.encode("utf-8"))
    started_at = utc_now()
    turn = run_agent(round_index, prompt, workspace)
    agent_ended_at = utc_now()

    diagnostics: list[str] = []
    if turn.status != "ok":
        diagnostics.append(f"agent session ended with status '{turn.status}'")
    raw, layout, problems = _read_layout(workspace / LAYOUT_FILE)
    diagnostics.extend(problems)
    layout_info: dict[str, Any] = {"present": raw is not None, "valid": layout is not None,
                                   "sha256": None, "kept": None, "changed": None}
    if raw is not None:
        kept = attempt_dir / LAYOUT_FILE
        atomic_write_bytes(kept, raw)
        layout_info.update(sha256=sha256_bytes(raw), kept=kept.relative_to(work).as_posix())
        previous_sha = ((previous or {}).get("layout") or {}).get("sha256")
        layout_info["changed"] = previous is None or layout_info["sha256"] != previous_sha

    prepare_info: dict[str, Any] = {"asset_set_sha256": None, "ran": False, "reused": False, "ok": False,
                                    "dir": None, "error": None}
    records: Mapping[str, Mapping[str, Any]] | None = None
    if layout is not None:
        try:
            key = asset_set_key(layout)
        except ValueError as exc:
            key = None
            prepare_info["error"] = str(exc)
            diagnostics.append(f"prepare not run: {exc}")
        if key is not None:
            prep_dir = work / "prepared" / key[:16]
            prepare_info.update(asset_set_sha256=key, dir=prep_dir.relative_to(work).as_posix())
            if key in prepared:
                records, prepare_info["reused"] = prepared[key], True
            else:
                prepare_info["ran"] = True
                try:
                    records = prepared[key] = dict(prepare_assets(attempt_dir / LAYOUT_FILE, prep_dir))
                except PrepareError as exc:
                    prepare_info["error"] = str(exc)
                    diagnostics.append(f"host prepare failed for this asset set: {exc}")
            prepare_info["ok"] = records is not None

    conformance = None
    if layout is not None:
        try:
            report = check_conformance(request, layout, rules)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            conformance = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "problems": []}
            diagnostics.append(f"conformance could not read the layout: {conformance['error']}")
        else:
            conformance = {"ok": report.ok, "problems": list(report.problems)}
            diagnostics.extend(f"conformance: {line}" for line in report.problems)
    plan_info: dict[str, Any] = {"ran": False, "ok": False, "diagnostics": [], "error": None}
    plan = None
    if layout is not None and records is not None:
        plan_info["ran"] = True
        try:
            descriptor = load_descriptor(layout, records)
            plan = planning.run_plan(layout, records, descriptor, spec_sha256=layout_info["sha256"])
        except (AttributeError, IRError, KeyError, TypeError, ValueError) as exc:
            plan_info["error"] = f"{type(exc).__name__}: {exc}"
            diagnostics.append(f"plan failed: {plan_info['error']}")
        else:
            plan_info.update(ok=bool(plan["ok"]), diagnostics=planning.plan_diagnostics(plan))
            diagnostics.extend(f"plan: {line}" for line in plan_info["diagnostics"])
            atomic_write_json(attempt_dir / "plan.json", plan)
            # 与 `scene_assemble.py plan` 写在同一 prepare 目录：`check --work <dir>` 可直接使用。
            atomic_write_json(work / prepare_info["dir"] / "plan.json", plan)
    elif layout is not None:
        diagnostics.append("plan not run: no asset records for this layout")

    check_info: dict[str, Any] = {"ran": False, "ok": False, "exit_code": None,
                                  "summary": None, "diagnostics": [], "path": None, "error": None}
    if layout is None or records is None or not plan_info["ok"]:
        check_info["error"] = "not run: no passing plan for this layout"
    else:
        check_info["ran"] = True
        try:
            result = run_check(attempt_dir / LAYOUT_FILE, work / prepare_info["dir"])
        except CheckError as exc:
            check_info.update(ok=False, ran=False, error=str(exc))
            diagnostics.append(f"check could not run: {exc}")
        else:
            check_info.update(ok=result.ok, exit_code=result.exit_code, summary=dict(result.summary),
                              diagnostics=list(result.diagnostics), error=result.error)
            if result.path is not None:
                try:
                    check_info["path"] = Path(result.path).relative_to(work).as_posix()
                except ValueError:
                    check_info["path"] = str(result.path)
            diagnostics.extend(result.diagnostics)

    visual_info, views = _run_visual(run_visual, check_info, attempt_dir, work, prepare_info, diagnostics)
    accepted = bool(conformance and conformance["ok"] and plan_info["ok"] and check_info["ran"] and check_info["ok"]
                    and visual_info["ran"] and visual_info["ok"])
    attempt = {
        "schema": ATTEMPT_SCHEMA, "round": round_index, "started_at": started_at,
        "agent_ended_at": agent_ended_at, "ended_at": utc_now(),
        "prompt_sha256": sha256_bytes(prompt.encode("utf-8")),
        "agent": {"status": turn.status, "call_ids": list(turn.call_ids), "fatal": turn.fatal},
        "layout": layout_info, "prepare": prepare_info, "conformance": conformance, "plan": plan_info,
        "check": check_info, "visual": visual_info, "diagnostics": diagnostics, "accepted": accepted,
    }
    _write_host_files(workspace / HOST_DIR, records=records, plan=plan, attempt=attempt, views=views)
    return attempt, turn.fatal


def _run_visual(run_visual: RunVisual, check_info: Mapping[str, Any], attempt_dir: Path, work: Path,
                prepare_info: Mapping[str, Any], diagnostics: list[str]) -> tuple[dict[str, Any], Path | None]:
    """check 通过才出图评审；图留在 `attempts/<n>/views/`。拒绝时每条 issue 是一行 `visual: ...` 诊断。"""
    info: dict[str, Any] = {"ran": False, "ok": False, "issues": [], "model": None, "response_id": None,
                            "views": None, "error": None}
    if not (check_info["ran"] and check_info["ok"]):
        info["error"] = "not run: check did not pass"
        return info, None
    out_dir = attempt_dir / VIEWS_DIR
    info["views"] = out_dir.relative_to(work).as_posix()
    try:
        result = run_visual(attempt_dir / LAYOUT_FILE, work / prepare_info["dir"], out_dir)
    except VisualError as exc:
        info["error"] = str(exc)
        diagnostics.append(f"visual could not run: {exc}")
        return info, out_dir if out_dir.is_dir() else None
    info.update(ran=True, ok=result.ok, issues=list(result.issues), model=result.model,
                response_id=result.response_id)
    if not result.ok:
        diagnostics.extend(f"visual: {issue}" for issue in result.issues)
    return info, out_dir


def _report(*, request_path: Path, request_bytes: bytes, request_id: str, work: Path,
            attempts: list[dict[str, Any]], max_rounds: int, stop_reason: str,
            layout_path: Path | None) -> dict[str, Any]:
    last = attempts[-1] if attempts else None
    accepted = bool(last and last["accepted"])
    verified = ["request conformance", "plan: footprint and kinematic reachability",
                "check: settle stability, penetration, placement probes (Isaac Lab)",
                "visual: fixed-view snapshots reviewed by a multimodal model"]
    report: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "request": {"path": str(request_path), "sha256": sha256_bytes(request_bytes), "request_id": request_id},
        "accepted": accepted,
        "stop_reason": stop_reason,
        "rounds": len(attempts),
        "max_rounds": max_rounds,
        "attempts_log": ATTEMPTS_FILE,
        "agent_call_ids": [cid for a in attempts for cid in a["agent"]["call_ids"]],
        "accepted_layout": None,
        "final": None if last is None else {key: last.get(key) for key in
                                             ("round", "layout", "prepare", "conformance", "plan", "check",
                                              "visual", "diagnostics")},
        "verified": verified if accepted else [],
        "not_verified": list(NOT_VERIFIED) if accepted else [],
        "next_step": None,
    }
    if accepted and layout_path is not None:
        prep_dir = last["prepare"]["dir"]
        report["accepted_layout"] = {"path": layout_path.relative_to(work).as_posix(),
                                     "sha256": last["layout"]["sha256"], "round": last["round"],
                                     "prepared_dir": prep_dir,
                                     "check_evidence": last["check"]["path"],
                                     "views": (last.get("visual") or {}).get("views")}
    else:
        report["next_step"] = "not accepted: inspect the final diagnostics and attempts, then rerun with more rounds"
    return report
