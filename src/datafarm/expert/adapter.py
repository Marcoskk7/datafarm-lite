"""Task adapter 配置：harness 所需的全部任务特定内容，都放在一个 JSON 文件里。

task adapter 说明要求 agent 构建什么（task/IR、verifier 及其精确通过标准、runtime facts）、
它可以读取什么以及绝不可见什么、harness 如何在一个 development seed 上运行 agent 编写的
expert 的 rollout、harness 如何独自评估隐藏的 holdout seeds，以及轮次预算。绝对路径只出现在
adapter 文件（``configs/expert-harness/*.json``）中，绝不出现在 harness 代码里。
"""

from __future__ import annotations

import copy
import dataclasses
import glob
import json
import os
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from datafarm.expert.util import ConfigError, deep_merge, expand, expand_all, human_duration
from datafarm.kernel.io import sha256_file, sha256_json
from datafarm.kernel.identifiers import logical_id, require_identity_profile
from datafarm.expert.task_ir import PROFILE as STAGE_GRAPH_PROFILE, validate_stage_graph

ADAPTER_SCHEMA = "datafarm.expert-harness.adapter/1"
HOLDOUT_SCHEMA = "datafarm.expert-harness.holdout-seeds/1"

AGENT_BACKENDS = ("claude", "codex", "codex-metered", "fake")
ROLLOUT_BACKENDS = ("command", "local", "fake")
ISOLATION_MODES = ("bwrap", "unshare", "none", "proot", "process")
ISOLATION_BASES = ("allowlist", "root_ro")
JUDGE_POINTS = ("release", "settled", "terminal", "any")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


# --------------------------------------------------------------------------- seeds


@dataclasses.dataclass(frozen=True)
class SeedSet:
    """agent 可以运行的 development seeds：闭区间范围加上显式列出的 seeds。"""

    ranges: tuple[tuple[int, int], ...] = ()
    explicit: frozenset[int] = frozenset()

    @classmethod
    def from_config(cls, raw: Mapping[str, Any]) -> "SeedSet":
        ranges = []
        for item in raw.get("ranges", []):
            if (not isinstance(item, (list, tuple)) or len(item) != 2
                    or not all(isinstance(v, int) and not isinstance(v, bool) for v in item)
                    or item[0] > item[1] or item[0] < 0):
                raise ConfigError(f"invalid seed range {item!r}")
            ranges.append((int(item[0]), int(item[1])))
        explicit = []
        for value in raw.get("explicit", []):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ConfigError(f"invalid explicit seed {value!r}")
            explicit.append(value)
        seeds = cls(tuple(ranges), frozenset(explicit))
        if not seeds.ranges and not seeds.explicit:
            raise ConfigError("the development seed set is empty")
        return seeds

    def __contains__(self, seed: object) -> bool:
        if not isinstance(seed, int) or isinstance(seed, bool):
            return False
        return seed in self.explicit or any(lo <= seed <= hi for lo, hi in self.ranges)

    def describe(self) -> str:
        parts = [f"{lo}–{hi}" if lo != hi else str(lo) for lo, hi in self.ranges]
        parts += [str(v) for v in sorted(self.explicit)]
        return ", ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {"ranges": [list(r) for r in self.ranges], "explicit": sorted(self.explicit)}


@dataclasses.dataclass(frozen=True)
class HoldoutSeed:
    seed: int
    family: str | None = None
    spare: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"seed": self.seed, "family": self.family, "spare": self.spare}


def load_holdout_seeds(path: str | Path) -> list[HoldoutSeed]:
    """Holdout seeds：JSON（``holdout-seeds/1``）或 operator 的文本行 ``<seed> [family]``。"""

    text = Path(path).read_text(encoding="utf-8")
    seeds: list[HoldoutSeed] = []
    stripped = text.lstrip()
    if stripped.startswith("{"):
        data = json.loads(text)
        if data.get("schema") != HOLDOUT_SCHEMA:
            raise ConfigError(f"{path}: not a {HOLDOUT_SCHEMA} file")
        for item in data.get("seeds", []):
            seed = item.get("seed")
            if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
                raise ConfigError(f"{path}: invalid holdout seed {item!r}")
            seeds.append(HoldoutSeed(seed, item.get("family"), bool(item.get("spare", False))))
    else:
        for number, line in enumerate(text.splitlines(), start=1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            fields = line.split()
            if not fields[0].isdigit():
                raise ConfigError(f"{path}:{number}: expected '<seed> [family]'")
            seeds.append(HoldoutSeed(int(fields[0]), fields[1] if len(fields) > 1 else None))
    if not [s for s in seeds if not s.spare]:
        raise ConfigError(f"{path}: no holdout seeds")
    if len({s.seed for s in seeds}) != len(seeds):
        raise ConfigError(f"{path}: duplicate holdout seeds")
    return seeds


def write_holdout_seeds(path: str | Path, seeds: Sequence[HoldoutSeed], *, note: str) -> None:
    from datafarm.expert.util import atomic_write_json

    atomic_write_json(path, {"schema": HOLDOUT_SCHEMA, "note": note,
                             "seeds": [s.to_dict() for s in seeds]}, mode=0o600)


# --------------------------------------------------------------------------- 预算


@dataclasses.dataclass(frozen=True)
class Budgets:
    wall_per_session_s: float
    total_wall_s: float
    max_counted_rollouts: int
    max_concurrent_rollouts: int
    max_sessions: int
    max_usd: float | None = None
    max_infra_failures: int = 20
    max_idle_sessions: int = 3
    final_grace_s: float = 300.0
    wait_cap_s: float = 200.0
    warn_before_wall_s: float = 900.0

    @classmethod
    def from_config(cls, raw: Mapping[str, Any]) -> "Budgets":
        fields = {f.name for f in dataclasses.fields(cls)}
        unknown = set(raw) - fields - {"comment"}
        if unknown:
            raise ConfigError(f"unknown budget keys {sorted(unknown)}")
        try:
            budgets = cls(**{k: v for k, v in raw.items() if k in fields})
        except TypeError as exc:
            raise ConfigError(f"incomplete budgets: {exc}") from exc
        for name in ("wall_per_session_s", "total_wall_s", "max_counted_rollouts",
                     "max_concurrent_rollouts", "max_sessions", "wait_cap_s"):
            value = getattr(budgets, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
                raise ConfigError(f"budget {name} must be a positive number")
        if budgets.max_usd is not None and budgets.max_usd <= 0:
            raise ConfigError("budget max_usd must be positive or null")
        if budgets.max_concurrent_rollouts > budgets.max_counted_rollouts:
            raise ConfigError("max_concurrent_rollouts exceeds max_counted_rollouts")
        if budgets.wait_cap_s > 240:
            raise ConfigError("wait_cap_s above 240 s lets the prompt cache expire between turns")
        return budgets

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    def describe(self) -> dict[str, str]:
        return {
            "max_counted_rollouts": str(self.max_counted_rollouts),
            "max_concurrent_rollouts": str(self.max_concurrent_rollouts),
            "total_wall": human_duration(self.total_wall_s),
            "wall_per_session": human_duration(self.wall_per_session_s),
            "max_sessions": str(self.max_sessions),
            "max_usd": "no limit" if self.max_usd is None else f"${self.max_usd:g}",
            "max_infra_failures": str(self.max_infra_failures),
            "wait_cap": f"{int(self.wait_cap_s)} s",
        }


# --------------------------------------------------------------------------- adapter


class TaskAdapter:
    """经过校验的 task adapter。``raw`` 是原样写入的 JSON；各访问器会展开 ``{vars}``。"""

    def __init__(self, raw: Mapping[str, Any], path: str | Path | None = None) -> None:
        self.raw: dict[str, Any] = copy.deepcopy(dict(raw))
        self.path = Path(path).resolve() if path else None
        self.dir = self.path.parent if self.path else Path.cwd()
        self._vars = self._resolve_vars(self.raw.get("vars", {}))
        self.validate()

    # ------------------------------------------------------------------ 加载

    @classmethod
    def load(cls, path: str | Path, overrides: Mapping[str, Any] | None = None) -> "TaskAdapter":
        target = Path(path)
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"cannot read adapter {target}: {exc}") from exc
        if overrides:
            raw = deep_merge(raw, overrides)
        from datafarm.config import expand as expand_runtime, load_bindings
        raw = expand_runtime(raw, load_bindings())
        return cls(raw, target)

    @staticmethod
    def _resolve_vars(raw_vars: Mapping[str, Any]) -> dict[str, str]:
        values: dict[str, str] = {}
        pending = dict(raw_vars)
        for _ in range(len(pending) + 1):
            progressed = False
            for name, template in list(pending.items()):
                try:
                    values[name] = expand(str(template), values)
                except ConfigError:
                    continue
                del pending[name]
                progressed = True
            if not pending:
                return values
            if not progressed:
                break
        raise ConfigError(f"unresolvable adapter vars: {sorted(pending)}")

    # ------------------------------------------------------------------ 辅助

    @property
    def sha256(self) -> str:
        return sha256_json(self.raw)

    @property
    def vars(self) -> dict[str, str]:
        return dict(self._vars)

    def x(self, value: Any, *, keep_env: bool = False, **extra: Any) -> Any:
        """用 adapter vars 加上 ``extra`` 展开 ``{placeholders}``。"""

        return expand_all(value, {**self._vars, **{k: str(v) for k, v in extra.items()}},
                          keep_env=keep_env)

    def section(self, name: str) -> dict[str, Any]:
        value = self.raw.get(name, {})
        if not isinstance(value, dict):
            raise ConfigError(f"adapter section {name!r} must be an object")
        return value

    # ------------------------------------------------------------------ 字段

    @property
    def task_id(self) -> str:
        return self.raw["task_id"]

    @property
    def title(self) -> str:
        return self.raw.get("title", self.task_id)

    @property
    def available(self) -> bool:
        return self.raw.get("status", "available") == "available"

    @property
    def budgets(self) -> Budgets:
        return Budgets.from_config(self.section("budgets"))

    @property
    def dev_seeds(self) -> SeedSet:
        return SeedSet.from_config(self.section("seeds").get("dev", {}))

    @property
    def verifier(self) -> dict[str, Any]:
        return self.section("verifier")

    @property
    def verifier_version(self) -> str:
        return str(self.verifier.get("version", ""))

    @property
    def brief_template_path(self) -> Path:
        return (self.dir / self.section("brief")["template"]).resolve()

    @property
    def agent(self) -> dict[str, Any]:
        return self.section("agent")

    @property
    def rollout(self) -> dict[str, Any]:
        return self.section("rollout")

    @property
    def holdout(self) -> dict[str, Any]:
        return self.section("holdout")

    @property
    def expert_policy(self) -> dict[str, Any]:
        return self.section("expert")

    def isolation(self, which: str) -> dict[str, Any]:
        return dict(self.section("isolation").get(which, {}))

    def price_table(self) -> dict[str, Any]:
        name = self.agent.get("price_table")
        if not name:
            return {}
        path = (self.dir / name).resolve()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"cannot read price table {path}: {exc}") from exc
        return data.get("models", {})

    def task_ir_sha256(self) -> str:
        return sha256_json({"task_id": self.task_id, "task_ir": self.raw.get("task_ir"),
                            "verifier": self.verifier})

    def readable_paths(self) -> list[str]:
        return self._paths(self.section("workspace").get("readable", []))

    def protected_paths(self) -> list[str]:
        paths = self._paths(self.section("workspace").get("protected", []))
        paths += self.judge_private_paths()
        return paths

    def judge_private_paths(self) -> list[str]:
        """生成的 Judge 的私有目录：冻结包及其所在的整个构建工作区（含 candidate.json 等源码副本）。"""
        if "judge_bundle" not in self.verifier:
            return []
        from datafarm.judge.integration import adapter_bundle
        bundle, _ = adapter_bundle(self)
        paths = [str(bundle)]
        # 编译器布局：<build work>/candidate-NN/frozen；兄弟文件与其他候选都带有判定源码。
        if bundle.name == "frozen" and bundle.parent.name.startswith("candidate-"):
            paths.append(str(bundle.parent.parent))
        return paths

    def _paths(self, patterns: Iterable[str], *, expand_globs: bool = True) -> list[str]:
        out: list[str] = []
        for pattern in patterns:
            value = os.path.expanduser(self.x(pattern))
            if expand_globs and any(ch in value for ch in "*?["):
                out.extend(sorted(glob.glob(value)))
            else:
                out.append(value)
        return [os.path.normpath(p) for p in out]

    def shell_paths(self, patterns: Iterable[str]) -> list[str]:
        """为生成的 job script 提供路径：``{env:NAME}`` 保持为 ``${NAME}``（在 GPU 节点上展开），
        其他 glob 在此处展开（所有 GPU 节点共享同一文件系统）。"""

        out: list[str] = []
        for pattern in patterns:
            value = self.x(pattern, keep_env=True)
            if "${" in value:
                out.append(value)
            elif any(ch in value for ch in "*?["):
                out.extend(sorted(glob.glob(value)))
            else:
                out.append(os.path.normpath(os.path.expanduser(value)))
        return out

    def display_paths(self, patterns: Iterable[str]) -> list[str]:
        """用 adapter vars 展开但不做 glob 的模式（用于 brief）。"""

        return [self.x(p, keep_env=True) for p in patterns]

    def manifest_paths(self) -> list[str]:
        files = list(self.verifier.get("files", []))
        files += list(self.section("manifest").get("files", []))
        paths = self._paths(files)
        if "judge_bundle" in self.verifier:
            # 冻结目录与其 manifest 中的全部依赖都纳入既有 ManifestGuard 检查范围。
            from datafarm.judge.integration import adapter_bundle
            bundle, _ = adapter_bundle(self)
            frozen = json.loads((bundle / "freeze.json").read_text(encoding="utf-8"))
            paths += [str(bundle), *frozen["manifest"]["entries"]]
        return paths

    def brief_template_sha256(self) -> str:
        return sha256_file(self.brief_template_path)

    # ------------------------------------------------------------------ 校验

    def validate(self) -> None:
        raw = self.raw
        if raw.get("schema") != ADAPTER_SCHEMA:
            raise ConfigError("unsupported adapter schema; new contract requires adapter/1")
        try:
            require_identity_profile(raw)
            logical_id(raw.get("task_id"), label="task_id")
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
        if raw.get("status", "available") not in ("available", "unavailable"):
            raise ConfigError("status must be 'available' or 'unavailable'")
        if not self.available:
            missing = raw.get("missing_interfaces")
            if not isinstance(missing, list) or not missing:
                raise ConfigError("an unavailable adapter must list its missing_interfaces")
            return
        for name in ("brief", "verifier", "seeds", "budgets", "agent", "rollout", "workspace",
                     "isolation", "expert", "holdout"):
            if name not in raw:
                raise ConfigError(f"adapter is missing section {name!r}")
        self.budgets  # noqa: B018 - validates
        self.dev_seeds  # noqa: B018
        if not self.brief_template_path.is_file():
            raise ConfigError(f"brief template {self.brief_template_path} does not exist")
        verifier = self.verifier
        if not verifier.get("version") or not verifier.get("name"):
            raise ConfigError("verifier needs a version and a name")
        points = verifier.get("judge_points", [])
        if not points or any(p not in JUDGE_POINTS for p in points):
            raise ConfigError(f"verifier.judge_points must be a non-empty subset of {JUDGE_POINTS}")
        if not verifier.get("criteria"):
            raise ConfigError("verifier.criteria must state the exact pass criteria")
        if "judge_bundle" in verifier:
            # 冻结 Judge 预检：内容锚点、task_id、条件 IDs、版本与 judge-result/1 协议须一致。
            from datafarm.judge.integration import adapter_bundle
            try:
                adapter_bundle(self)
            except (ValueError, OSError, KeyError) as exc:
                raise ConfigError("Frozen judge preflight failed: " + str(exc)) from exc
        task_ir = raw.get("task_ir")
        if isinstance(task_ir, Mapping) and task_ir.get('profile') == 'request-task/1':
            from datafarm.task.request_profile import validate_task_payload
            try:
                validate_task_payload(task_ir)
                if task_ir['task_id'] != self.task_id:
                    raise ValueError('adapter task identity differs from request task')
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc
        if isinstance(task_ir, Mapping) and task_ir.get("profile") == STAGE_GRAPH_PROFILE:
            # 有类型标注的 task contract 必须在准备任何轮次之前结构正确，并映射到冻结的 judge 上；
            # summary 形式的 task_ir（较旧的 adapter）保持不变。
            ids = verifier.get("criterion_ids")
            problems = validate_stage_graph(task_ir, judge_criteria=list(ids) if isinstance(ids, list) else None)
            if problems:
                raise ConfigError("task_ir stage graph is invalid: " + "; ".join(problems))
        agent = self.agent
        if agent.get("backend") not in AGENT_BACKENDS:
            raise ConfigError(f"agent.backend must be one of {AGENT_BACKENDS}")
        if not agent.get("model"):
            raise ConfigError("agent.model is required")
        rollout = self.rollout
        if rollout.get("backend") not in ROLLOUT_BACKENDS:
            raise ConfigError(f"rollout.backend must be one of {ROLLOUT_BACKENDS}")
        if rollout.get("backend") in ("command", "local"):
            dev_worker = (rollout.get("dev_only") is True and
                          self.isolation("rollout").get("mode") in ("process", "proot"))
            for key in (("sim",) if dev_worker else ("sim", "judge", "verdict")):
                if key not in rollout:
                    raise ConfigError(f"rollout.{key} is required for backend {rollout['backend']}")
            if not isinstance(rollout["sim"].get("argv"), list) or not rollout["sim"]["argv"]:
                raise ConfigError("rollout.sim.argv must be a non-empty list")
            if not dev_worker and (not rollout["verdict"].get("file") or not rollout["verdict"].get("success")):
                raise ConfigError("rollout.verdict needs 'file' and 'success'")
        if "dev_outcome" in rollout:
            # 开发 rollout 只记录执行（不经 Judge）；冻结 Judge 只判定最终稿（holdout）。
            dev = rollout["dev_outcome"]
            rel = dev.get("file") if isinstance(dev, Mapping) else None
            if (not isinstance(dev, Mapping) or set(dev) != {"schema", "file"}
                    or dev.get("schema") != "execution-summary/1" or not isinstance(rel, str) or not rel
                    or Path(rel).is_absolute() or ".." in Path(rel).parts):
                raise ConfigError("rollout.dev_outcome must be {schema: execution-summary/1, file: <relative run-dir path>}")
        if rollout.get("backend") == "command" and not rollout.get("submit", {}).get("argv"):
            raise ConfigError("rollout.submit.argv is required for the command backend")
        for which in ("agent", "rollout"):
            iso = self.isolation(which)
            if iso.get("mode") == "process":
                if (set(iso) - {'mode','acknowledge_weak_isolation','base'}
                        or iso.get('acknowledge_weak_isolation') is not True
                        or ('base' in iso and (which != 'agent' or iso['base'] != 'allowlist'))):
                    raise ConfigError("process requires explicit acknowledgement without fallback or mounts")
                if which == "agent":
                    if agent.get("auth") or agent.get("env"):
                        raise ConfigError("process waiter cannot inherit author credentials or custom environment")
                else:
                    validate_weak_rollout(raw, purpose='dev' if rollout.get('dev_only') is True else None)
            if iso.get("fallback") == "process":
                raise ConfigError("process cannot be a fallback")
            if iso.get("mode") == "proot":
                if which == "agent":
                    validate_proot_author(iso, agent)
                else:
                    validate_proot_rollout(raw, purpose='dev' if rollout.get('dev_only') is True else None)
            if iso.get("mode") not in ISOLATION_MODES:
                raise ConfigError(f"isolation.{which}.mode must be one of {ISOLATION_MODES}")
            if iso.get("fallback") == "proot":
                raise ConfigError("PRoot must be selected explicitly, never as an isolation fallback")
            if iso.get("fallback") not in (None, *ISOLATION_MODES):
                raise ConfigError(f"isolation.{which}.fallback is invalid")
            if iso.get("base", "allowlist") not in ISOLATION_BASES:
                raise ConfigError(f"isolation.{which}.base must be one of {ISOLATION_BASES}")
            run_as = iso.get("run_as")
            if run_as is not None and not (isinstance(run_as, dict) and isinstance(run_as.get("uid"), int)
                                           and isinstance(run_as.get("gid"), int)):
                raise ConfigError(f"isolation.{which}.run_as must be null or {{uid, gid}}")
        if 'trusted_scene' in rollout and self.isolation('rollout').get('mode') not in ('proot','process'):
            validate_trusted_scene_rollout(raw)
        policy = self.expert_policy
        if not policy.get("allowed_imports"):
            raise ConfigError("expert.allowed_imports must be a non-empty list")
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", str(policy.get("default_class", "X"))):
            raise ConfigError("expert.default_class must be a Python identifier")
        for pattern in (self.section("workspace").get("readable", [])
                        + self.section("workspace").get("protected", [])):
            value = self.x(pattern, keep_env=True)
            if not (os.path.isabs(value) or value.startswith("/") or value.startswith("~") or value.startswith("${")):
                raise ConfigError(f"workspace path {pattern!r} must be absolute")
        for fact in self.raw.get("runtime_facts", []):
            if not fact.get("id") or not fact.get("text") or not isinstance(fact.get("must_mention", []), list):
                raise ConfigError(f"invalid runtime fact {fact!r}")

    def describe(self) -> dict[str, Any]:
        return {"task_id": self.task_id, "title": self.title, "adapter": str(self.path),
                "adapter_sha256": self.sha256, "verifier": self.verifier_version,
                "budgets": self.budgets.to_dict(), "dev_seeds": self.dev_seeds.describe(),
                "agent": {"backend": self.agent.get("backend"), "model": self.agent.get("model")},
                "rollout_backend": self.rollout.get("backend")}


def validate_holdout_against_dev(seeds: Sequence[HoldoutSeed], dev: SeedSet) -> None:
    overlap = sorted(s.seed for s in seeds if s.seed in dev)
    if overlap:
        raise ConfigError(f"{len(overlap)} holdout seeds are also development seeds")


def validate_proot_author(iso, agent):
    """Explicitly authorized weak author path translation, not OS containment.

    Existing workspace/AST/broker/source guards remain. Never inherit provider
    credentials or claim readonly/network/PID/UID isolation through PRoot.
    """
    allowed = {'mode', 'acknowledge_weak_isolation', 'base', 'proot_bin', 'system_ro',
               'extra_ro', 'extra_masked', 'share_net', 'run_as'}
    if (not isinstance(iso, Mapping) or set(iso)-allowed
            or iso.get('mode') != 'proot' or iso.get('acknowledge_weak_isolation') is not True):
        raise ConfigError('PRoot author needs explicit weak-isolation acknowledgement and no fallback')
    if iso.get('base', 'allowlist') != 'allowlist':
        raise ConfigError('PRoot author requires explicit allowlist guest paths')
    if iso.get('share_net', True) is not True or iso.get('run_as') is not None:
        raise ConfigError('PRoot author cannot claim network or real UID isolation')
    binary = iso.get('proot_bin')
    if binary is not None and (not isinstance(binary, str) or not Path(binary).is_absolute()):
        raise ConfigError('PRoot author executable must be an explicit absolute path')
    auth = agent.get('auth', {})
    if (not isinstance(auth, Mapping) or auth.get('env_passthrough') or auth.get('ro_bind')):
        raise ConfigError('PRoot author provider credentials must remain on trusted host')
    return True


def validate_proot_rollout(raw, *, purpose=None):
    if raw.get('isolation', {}).get('rollout', {}).get('mode') != 'proot':
        raise ConfigError('PRoot explicitly required')
    return validate_weak_rollout(raw, purpose=purpose)


def validate_weak_rollout(raw, *, purpose=None):
    """Only the pinned scene host may launch a weak worker."""
    iso = raw.get('isolation', {}).get('rollout', {})
    if (set(iso) != {'mode','acknowledge_weak_isolation'} or iso.get('mode') not in ('process','proot')
            or iso.get('acknowledge_weak_isolation') is not True):
        raise ConfigError('PRoot rollout needs explicit weak isolation and no fallback/readonly options')
    rollout = raw.get('rollout', {})
    trusted = rollout.get('trusted_scene', {})
    if (not isinstance(trusted,dict) or set(trusted) != {'entry','configuration_sha256','factory_sha256'}
            or trusted.get('entry') != 'datafarm.entry.scene_job'
            or any(not re.fullmatch('[0-9a-f]{64}',str(trusted.get(k,''))) for k in ('configuration_sha256','factory_sha256'))):
        raise ConfigError('PRoot rollout requires pinned trusted scene entry/configuration')
    argv = rollout.get('sim', {}).get('argv', [])
    if not isinstance(argv,list) or len(argv) < 3 or argv[1:3] != ['-m','datafarm.entry.scene_job']:
        raise ConfigError('PRoot cannot delegate an arbitrary simulator command')
    expected = {'--factory':None,'--factory-sha256':trusted['factory_sha256'],
                '--config':None,'--config-sha256':trusted['configuration_sha256'],
                '--expert':None,'--seed':None,'--attempt-id':None,'--output':None}
    if iso['mode'] == 'process':
        expected['--expert-isolation'] = 'process'
    if len(argv[3:]) != 2*len(expected):
        raise ConfigError('PRoot scene argv has unexpected or missing options')
    options = dict(zip(argv[3::2],argv[4::2]))
    if set(options) != set(expected) or any(not isinstance(v,str) or not v for v in argv):
        raise ConfigError('PRoot scene argv must contain exact trusted options')
    if any(options[k] != v for k,v in expected.items() if v is not None):
        raise ConfigError('PRoot scene config/factory pin mismatch')
    # Host-owned adapter flag is source-pinned; author requests cannot set it.
    # Omitted/non-dev purpose never inherits the development exemption.
    dev_only = rollout.get('dev_only', False)
    if type(dev_only) is not bool:
        raise ConfigError('rollout.dev_only must be an explicit host-owned boolean')
    if dev_only:
        if purpose != 'dev':
            raise ConfigError('DEV_ONLY PRoot cannot authorize formal/holdout/submit work')
        dev = rollout.get('dev_outcome')
        rel = dev.get('file') if isinstance(dev, Mapping) else None
        if (not isinstance(dev, Mapping) or set(dev) != {'schema', 'file'}
                or dev.get('schema') != 'execution-summary/1' or not isinstance(rel, str) or not rel
                or Path(rel).is_absolute() or '..' in Path(rel).parts
                or rel in ('.', './') or any(c in rel for c in '\r\n\x00')):
            raise ConfigError('DEV_ONLY PRoot requires a valid relative execution-summary/1 dev_outcome')
        return True
    if 'judge_bundle' not in raw.get('verifier', {}) or rollout.get('verdict',{}).get('schema') != 'judge-result/1':
        raise ConfigError('PRoot scene rollout requires an independently frozen structured Judge')
    return True


def validate_trusted_scene_rollout(raw):
    """Authorize only the pinned scene_job host; the guest remains strong bwrap.

    These declarations are host-owned deployment inputs, not a trust certificate.
    The entry rechecks file bytes; a matching hash never authorizes arbitrary argv.
    """
    iso = raw.get('isolation', {}).get('rollout', {})
    if not isinstance(iso, dict) or iso != {'mode': 'bwrap'}:
        raise ConfigError('trusted bwrap scene requires exact bwrap isolation; no fallback or downgrade')
    rollout = raw.get('rollout', {})
    trusted = rollout.get('trusted_scene')
    if (not isinstance(trusted, dict)
            or set(trusted) != {'entry', 'configuration_sha256', 'factory_sha256', 'expert_isolation'}
            or trusted['entry'] != 'datafarm.entry.scene_job' or trusted['expert_isolation'] != 'bwrap'
            or any(not isinstance(trusted[k], str) or not re.fullmatch('[0-9a-f]{64}', trusted[k])
                   for k in ('configuration_sha256', 'factory_sha256'))):
        raise ConfigError('trusted bwrap scene requires exact entry/configuration/factory pins')
    sim = rollout.get('sim', {})
    if not isinstance(sim, dict) or set(sim) != {'argv', 'cwd', 'log', 'requires_output',
                                               'writable_run_subdirs', 'timeout_s'}:
        raise ConfigError('trusted bwrap scene requires exact sim fields')
    argv = sim['argv']
    if (not isinstance(argv, list) or len(argv) != 21
            or any(not isinstance(v, str) or not v or any(c in v for c in '\r\n\x00') for v in argv)
            or argv[1:3] != ['-m', 'datafarm.entry.scene_job']):
        raise ConfigError('trusted bwrap scene cannot delegate arbitrary commands')
    # Pin an explicit interpreter path, not a PATH alias or shell wrapper.
    def host_path(value):
        return (os.path.isabs(value) and not any(c in value for c in '$`{}')
                and '..' not in Path(value).parts)
    if not host_path(argv[0]) or not re.fullmatch(r'python(?:[0-9]+(?:\.[0-9]+)*)?(?:\.exe)?', Path(argv[0]).name):
        raise ConfigError('trusted bwrap scene requires an absolute Python interpreter')
    expected = {'--factory': None, '--factory-sha256': trusted['factory_sha256'],
                '--config': None, '--config-sha256': trusted['configuration_sha256'],
                '--expert': '{run_dir}/expert_snapshot.py:{expert_class}',
                '--seed': '{seed}', '--attempt-id': '{attempt_id}',
                '--output': '{run_dir}/native-parent/native', '--expert-isolation': 'bwrap'}
    options = dict(zip(argv[3::2], argv[4::2]))
    if (set(options) != set(expected)
            or any(options[k] != v for k, v in expected.items() if v is not None)
            or not all(host_path(options[k]) for k in ('--factory', '--config'))):
        raise ConfigError('trusted bwrap scene argv has unexpected options, paths or pin mismatch')
    if (sim['cwd'] != '{run_dir}' or sim['log'] != 'sim.log'
            or sim['requires_output'] != 'native-parent/native/episode-ref.json'
            or sim['writable_run_subdirs'] != ['native-parent']
            or type(sim['timeout_s']) is not int or not 0 < sim['timeout_s'] <= 3600):
        raise ConfigError('trusted bwrap scene requires the bounded snapshot/output layout')
    bundle = raw.get('verifier', {}).get('judge_bundle')
    if (not isinstance(bundle, dict) or set(bundle) != {'directory', 'sha256'}
            or not isinstance(bundle['directory'], str) or not host_path(bundle['directory'])
            or not isinstance(bundle['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', bundle['sha256'])
            or rollout.get('verdict', {}).get('schema') != 'judge-result/1'):
        raise ConfigError('trusted bwrap scene requires an externally pinned structured Judge')
    if rollout.get('backend') not in ('local', 'command'):
        raise ConfigError('trusted bwrap scene requires a real job backend')
    return True
