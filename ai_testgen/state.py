"""运行目录、状态文件与人工审批门禁。

目录结构（按项目隔离产物）：

    work/api-testgen/<project>/<run-id>/
        inputs/00-prd.md
        spec/01-operations.json
        spec/01-operations-summary.md
        points/02-test-points.yaml
        points/02-test-points.validation.md
        cases/03-generated/
        validation/04-validation.md
        state.json
        manifest.md
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = ROOT / "work" / "api-testgen"
LATEST_FILE = WORK_ROOT / "latest.txt"
PUBLISHED_ROOT = ROOT / "test_cases" / "api" / "generated"

STAGE_ORDER = ["spec", "points", "cases"]
NEXT_STAGE = {"spec": "points", "points": "cases", "cases": "publish"}

PATHS = {
    "prd": Path("inputs/00-prd.md"),
    "catalog": Path("spec/01-operations.json"),
    "summary": Path("spec/01-operations-summary.md"),
    "points": Path("points/02-test-points.yaml"),
    "points_report": Path("points/02-test-points.validation.md"),
    "generated_dir": Path("cases/03-generated"),
    "validation": Path("validation/04-validation.md"),
}

ARTIFACT_LABELS = [
    ("PRD", PATHS["prd"]),
    ("接口目录", PATHS["catalog"]),
    ("接口摘要", PATHS["summary"]),
    ("测试点", PATHS["points"]),
    ("测试点校验报告", PATHS["points_report"]),
    ("生成草稿目录", PATHS["generated_dir"]),
    ("生成校验报告", PATHS["validation"]),
]


class TestgenError(Exception):
    """流水线通用错误。"""


class GateError(TestgenError):
    """审批门禁未通过。"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_project(project: str) -> str:
    name = str(project or "").strip()
    if not name:
        raise TestgenError("project 不能为空，请使用 --project <项目名>")
    if name in {".", ".."} or name.startswith("."):
        raise TestgenError("project 不能以点开头，也不能是 . 或 ..")
    if len(name) > 80:
        raise TestgenError("project 名称过长（最多 80 个字符）")
    if any(ch in name for ch in '\\/:*?"<>|') or any(ord(ch) < 32 for ch in name):
        raise TestgenError('project 名称不能包含 \\ / : * ? " < > | 或控制字符')
    return name


def validate_run_id(run_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id or ""):
        raise TestgenError(
            "run-id 只能包含字母、数字、点、下划线和连字符，且不能以符号开头"
        )
    return run_id


def run_dir(project: str, run_id: str) -> Path:
    return WORK_ROOT / validate_project(project) / validate_run_id(run_id)


def state_path(project: str, run_id: str) -> Path:
    return run_dir(project, run_id) / "state.json"


def _parse_latest() -> tuple[str, str] | None:
    if not LATEST_FILE.exists():
        return None
    raw = LATEST_FILE.read_text(encoding="utf-8").strip()
    if not raw:
        return None
    if "/" not in raw:
        return None
    project, run_id = raw.split("/", 1)
    try:
        return validate_project(project), validate_run_id(run_id)
    except TestgenError:
        return None


def update_latest(project: str, run_id: str) -> None:
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    LATEST_FILE.write_text(f"{project}/{run_id}", encoding="utf-8")


def resolve_run(
    project: str | None = None,
    run_id: str | None = None,
) -> tuple[str, str]:
    """解析 (project, run_id)。

    支持：
    - --project P --run-id R
    - --project P（使用该项目最近一次 run）
    - --run-id P/R
    - --run-id R（在所有项目中查找唯一匹配，或匹配 latest）
    - 都不传（使用 latest）
    """
    if run_id and "/" in run_id and not project:
        project, run_id = run_id.split("/", 1)

    if project:
        proj = validate_project(project)
        if run_id:
            return proj, validate_run_id(run_id)
        latest = _parse_latest()
        if latest and latest[0] == proj:
            return latest
        project_dir = WORK_ROOT / proj
        candidates = sorted(project_dir.glob("*/state.json")) if project_dir.exists() else []
        if len(candidates) == 1:
            return proj, candidates[0].parent.name
        if candidates:
            raise TestgenError(
                f"项目 {proj} 下存在多个 run，请指定 --run-id："
                + ", ".join(path.parent.name for path in candidates)
            )
        raise TestgenError(f"项目 {proj} 下没有找到任何 run")

    if run_id:
        rid = validate_run_id(run_id)
        latest = _parse_latest()
        if latest and latest[1] == rid:
            return latest
        matches = [
            path.parent.parent.name
            for path in WORK_ROOT.glob(f"*/{rid}/state.json")
        ]
        if len(matches) == 1:
            return matches[0], rid
        if len(matches) > 1:
            raise TestgenError(
                f"多个项目包含 run-id {rid}，请指定 --project："
                + ", ".join(sorted(matches))
            )
        raise TestgenError(f"找不到 run：{rid}")

    latest = _parse_latest()
    if latest:
        return latest
    raise TestgenError(
        "没有找到任何 run，请先执行：python -m ai_testgen init --project <项目名> ..."
    )


def load_state(
    project: str | None = None,
    run_id: str | None = None,
) -> dict:
    proj, rid = resolve_run(project, run_id)
    path = state_path(proj, rid)
    if not path.exists():
        raise TestgenError(f"找不到状态文件：{path}")
    state = json.loads(path.read_text(encoding="utf-8"))
    state.setdefault("project", proj)
    state.setdefault("run_id", rid)
    return state


def write_manifest(state: dict) -> None:
    directory = run_dir(state["project"], state["run_id"])
    lines = [
        f"# AI Testgen Run: {state['project']} / {state['run_id']}",
        "",
        f"- 项目：{state['project']}",
        f"- Run：{state['run_id']}",
        f"- 标题：{state.get('title', '')}",
        f"- 创建时间：{state.get('created_at', '')}",
        f"- Swagger：{state.get('swagger_source', '')}",
        f"- PRD：{state.get('prd_source', '')}",
        f"- 当前阶段：{state.get('current_stage')}",
        f"- 状态：{state.get('status')}",
        f"- 校验通过：{state.get('validation_passed', False)}",
        "",
        "## 已审批",
        "",
    ]
    approved = state.get("approved", {})
    if approved:
        for stage, info in approved.items():
            lines.append(f"- {stage}: {info.get('at')} {info.get('note', '')}".rstrip())
    else:
        lines.append("- 无")

    lines.extend(["", "## 产物", ""])
    for label, relative in ARTIFACT_LABELS:
        path = directory / relative
        if path.exists():
            kind = "dir" if path.is_dir() else "file"
            lines.append(f"- {label}：`{relative.as_posix()}` ({kind})")

    lines.extend(
        [
            "",
            "## 下一步",
            "",
            f"- {next_action(state)}",
            "",
            "## 审批记录",
            "",
        ]
    )
    for item in state.get("history", []):
        lines.append(
            f"- {item.get('at')} `{item.get('event')}` {item.get('detail', '')}".rstrip()
        )
    lines.append("")
    (directory / "manifest.md").write_text("\n".join(lines), encoding="utf-8")


def save_state(state: dict) -> None:
    path = state_path(state["project"], state["run_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    tmp.replace(path)
    write_manifest(state)
    update_latest(state["project"], state["run_id"])


def create_run(
    project: str,
    run_id: str,
    title: str,
    swagger_source: str,
    prd_source: str,
) -> dict:
    proj = validate_project(project)
    rid = validate_run_id(run_id)
    directory = run_dir(proj, rid)
    if directory.exists():
        raise TestgenError(f"run 已存在：{directory}，请换一个 --run-id")
    directory.mkdir(parents=True)
    state = {
        "project": proj,
        "run_id": rid,
        "title": title or rid,
        "created_at": now_iso(),
        "swagger_source": swagger_source,
        "prd_source": prd_source,
        "prd_markdown": PATHS["prd"].as_posix(),
        "current_stage": "spec",
        "status": "in_progress",
        "approved": {},
        "validation_passed": False,
        "history": [
            {
                "at": now_iso(),
                "event": "init",
                "detail": f"project={proj}; run={rid}; swagger={swagger_source}; prd={prd_source}",
            }
        ],
    }
    save_state(state)
    return state


def append_history(state: dict, event: str, detail: str = "") -> None:
    state.setdefault("history", []).append(
        {"at": now_iso(), "event": event, "detail": detail}
    )


def require_approved(state: dict, stage: str) -> None:
    if stage not in state.get("approved", {}):
        raise GateError(
            f"阶段 {stage} 尚未审核通过；请先执行：\n"
            f"  python -m ai_testgen approve --stage {stage} "
            f"--project {state['project']} --run-id {state['run_id']} --note \"审核通过\""
        )


def reset_downstream(state: dict, stage: str) -> None:
    """产物发生变化时，清除该阶段及其后续阶段的审批记录。"""
    if stage not in STAGE_ORDER:
        return
    for downstream in STAGE_ORDER[STAGE_ORDER.index(stage):]:
        state.get("approved", {}).pop(downstream, None)
    state["validation_passed"] = False


def _run_flags(state: dict) -> str:
    return f"--project {state['project']} --run-id {state['run_id']}"


def approve(
    project: str | None,
    run_id: str | None,
    stage: str,
    note: str = "",
) -> dict:
    if stage not in STAGE_ORDER:
        raise TestgenError(f"未知阶段：{stage}，可选：{', '.join(STAGE_ORDER)}")
    state = load_state(project, run_id)
    flags = _run_flags(state)
    if stage in state.get("approved", {}):
        raise TestgenError(f"阶段 {stage} 已经批准过")
    if state.get("current_stage") != stage:
        raise GateError(
            f"当前阶段是 {state.get('current_stage')}，不能批准 {stage}；"
            f"请先执行 python -m ai_testgen status {flags}"
        )
    if state.get("status") != "waiting_review":
        raise GateError(
            f"阶段 {stage} 当前状态是 {state.get('status')}，不是 waiting_review；"
            "请先生成并校验该阶段产物"
        )
    if stage == "cases" and not state.get("validation_passed"):
        raise GateError(
            f"cases 阶段尚未通过 validate，请先运行 python -m ai_testgen validate {flags}"
        )

    state.setdefault("approved", {})[stage] = {
        "at": now_iso(),
        "note": note or "",
    }
    next_stage = NEXT_STAGE[stage]
    state["current_stage"] = next_stage
    state["status"] = "ready_to_publish" if next_stage == "publish" else "ready"
    append_history(state, "approve", f"stage={stage}; note={note}")
    save_state(state)
    return state


def reject(
    project: str | None,
    run_id: str | None,
    stage: str,
    note: str = "",
) -> dict:
    if stage not in STAGE_ORDER:
        raise TestgenError(f"未知阶段：{stage}，可选：{', '.join(STAGE_ORDER)}")
    state = load_state(project, run_id)
    index = STAGE_ORDER.index(stage)
    for downstream in STAGE_ORDER[index:]:
        state.get("approved", {}).pop(downstream, None)
    state["current_stage"] = stage
    state["status"] = "needs_changes"
    state["validation_passed"] = False
    append_history(state, "reject", f"stage={stage}; note={note}")
    save_state(state)
    return state


def set_waiting_review(state: dict, stage: str) -> None:
    state["current_stage"] = stage
    state["status"] = "waiting_review"


def next_action(state: dict) -> str:
    stage = state.get("current_stage")
    status = state.get("status")
    flags = _run_flags(state)
    prefix = "python -m ai_testgen"
    if status == "published":
        return (
            f"已发布到 test_cases/api/generated/{state['project']}/，"
            "可运行 pytest 验证"
        )
    if status == "in_progress" and stage == "spec":
        return f"{prefix} spec {flags}"
    if status == "waiting_review":
        if stage == "cases":
            return (
                f"人工审核 {PATHS['generated_dir'].as_posix()}/ 并补充断言，然后执行："
                f"{prefix} validate {flags}；"
                f"通过后再执行：{prefix} approve --stage cases {flags}"
            )
        review = {
            "spec": f"{PATHS['catalog'].as_posix()} / {PATHS['summary'].as_posix()}",
            "points": f"{PATHS['points'].as_posix()} / {PATHS['points_report'].as_posix()}",
        }.get(stage, "")
        return (
            f"人工审核 {review} 后执行："
            f"{prefix} approve --stage {stage} {flags} --note \"审核通过\""
        )
    if status == "needs_changes":
        if stage == "spec":
            return f"修复问题后执行：{prefix} spec {flags}"
        if stage == "points":
            return (
                f"修改 {PATHS['points'].as_posix()} 后执行："
                f"{prefix} points {flags}"
            )
        if stage == "cases":
            return (
                f"修改 {PATHS['generated_dir'].as_posix()}/ 后执行："
                f"{prefix} validate {flags}"
            )
    if status == "ready" and stage == "points":
        return (
            f"让 agent 阅读 prompts/02-test-points.md 生成 "
            f"{PATHS['points'].as_posix()}，然后执行：{prefix} points {flags}"
        )
    if status == "ready" and stage == "cases":
        return f"{prefix} render {flags}"
    if status == "ready_to_publish":
        return f"{prefix} publish {flags}"
    return f"{prefix} status {flags}"
