"""运行目录、状态文件与人工审批门禁。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = ROOT / "work" / "api-testgen"
LATEST_FILE = WORK_ROOT / "latest.txt"

STAGE_ORDER = ["spec", "points", "cases"]
NEXT_STAGE = {"spec": "points", "points": "cases", "cases": "publish"}
ARTIFACTS = {
    "spec": ["01-operations.json", "01-operations-summary.md"],
    "points": ["02-test-points.yaml", "02-test-points.validation.md"],
    "cases": ["03-generated", "04-validation.md"],
}


class TestgenError(Exception):
    """流水线通用错误。"""


class GateError(TestgenError):
    """审批门禁未通过。"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_run_id(run_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id or ""):
        raise TestgenError(
            "run-id 只能包含字母、数字、点、下划线和连字符，且不能以符号开头"
        )
    return run_id


def run_dir(run_id: str) -> Path:
    return WORK_ROOT / validate_run_id(run_id)


def state_path(run_id: str) -> Path:
    return run_dir(run_id) / "state.json"


def resolve_run_id(run_id: str | None = None) -> str:
    if run_id:
        return validate_run_id(run_id)
    if not LATEST_FILE.exists():
        raise TestgenError("没有找到任何 run，请先执行 python -m ai_testgen init")
    latest = LATEST_FILE.read_text(encoding="utf-8").strip()
    if not latest:
        raise TestgenError("latest.txt 为空，请显式传入 --run-id")
    return validate_run_id(latest)


def update_latest(run_id: str) -> None:
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    LATEST_FILE.write_text(run_id, encoding="utf-8")


def load_state(run_id: str | None = None) -> dict:
    rid = resolve_run_id(run_id)
    path = state_path(rid)
    if not path.exists():
        raise TestgenError(f"找不到状态文件：{path}")
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    path = state_path(state["run_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    tmp.replace(path)
    write_manifest(state)
    update_latest(state["run_id"])


def create_run(
    run_id: str,
    title: str,
    swagger_source: str,
    prd_source: str,
    prd_markdown_name: str = "00-prd.md",
) -> dict:
    rid = validate_run_id(run_id)
    directory = run_dir(rid)
    if directory.exists():
        raise TestgenError(f"run 已存在：{directory}，请换一个 --run-id")
    directory.mkdir(parents=True)
    state = {
        "run_id": rid,
        "title": title or rid,
        "created_at": now_iso(),
        "swagger_source": swagger_source,
        "prd_source": prd_source,
        "prd_markdown": prd_markdown_name,
        "current_stage": "spec",
        "status": "in_progress",
        "approved": {},
        "validation_passed": False,
        "history": [
            {
                "at": now_iso(),
                "event": "init",
                "detail": f"swagger={swagger_source}; prd={prd_source}",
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
            f"  python -m ai_testgen approve --stage {stage} --note \"审核通过\""
        )


def reset_downstream(state: dict, stage: str) -> None:
    """产物发生变化时，清除该阶段及其后续阶段的审批记录。"""
    if stage not in STAGE_ORDER:
        return
    for downstream in STAGE_ORDER[STAGE_ORDER.index(stage):]:
        state.get("approved", {}).pop(downstream, None)
    state["validation_passed"] = False


def approve(run_id: str | None, stage: str, note: str = "") -> dict:
    if stage not in STAGE_ORDER:
        raise TestgenError(f"未知阶段：{stage}，可选：{', '.join(STAGE_ORDER)}")
    state = load_state(run_id)
    if stage in state.get("approved", {}):
        raise TestgenError(f"阶段 {stage} 已经批准过")
    if state.get("current_stage") != stage:
        raise GateError(
            f"当前阶段是 {state.get('current_stage')}，不能批准 {stage}；"
            f"请先执行 python -m ai_testgen status"
        )
    if state.get("status") != "waiting_review":
        raise GateError(
            f"阶段 {stage} 当前状态是 {state.get('status')}，不是 waiting_review；"
            "请先生成并校验该阶段产物"
        )
    if stage == "cases" and not state.get("validation_passed"):
        raise GateError("cases 阶段尚未通过 validate，请先运行 python -m ai_testgen validate")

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


def reject(run_id: str | None, stage: str, note: str = "") -> dict:
    if stage not in STAGE_ORDER:
        raise TestgenError(f"未知阶段：{stage}，可选：{', '.join(STAGE_ORDER)}")
    state = load_state(run_id)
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
    run_id = state.get("run_id")
    prefix = f"python -m ai_testgen"
    if status == "published":
        return "已发布到 test_cases/api/generated/，可运行 pytest 验证"
    if status == "in_progress" and stage == "spec":
        return f"{prefix} spec --run-id {run_id}"
    if status == "waiting_review":
        if stage == "cases":
            return (
                f"人工审核 03-generated/ 并补充断言，然后执行："
                f"{prefix} validate --run-id {run_id}；"
                f"通过后再执行：{prefix} approve --stage cases --run-id {run_id}"
            )
        review = {
            "spec": "01-operations.json / 01-operations-summary.md",
            "points": "02-test-points.yaml / 02-test-points.validation.md",
        }.get(stage, "")
        return (
            f"人工审核 {review} 后执行："
            f"{prefix} approve --stage {stage} --run-id {run_id} --note \"审核通过\""
        )
    if status == "needs_changes":
        if stage == "spec":
            return f"修复问题后执行：{prefix} spec --run-id {run_id}"
        if stage == "points":
            return (
                f"修改 02-test-points.yaml 后执行："
                f"{prefix} points --run-id {run_id}"
            )
        if stage == "cases":
            return (
                f"修改 03-generated/ 后执行："
                f"{prefix} validate --run-id {run_id}"
            )
    if status == "ready" and stage == "points":
        return (
            "让 agent 阅读 prompts/02-test-points.md 生成 02-test-points.yaml，"
            f"然后执行：{prefix} points --run-id {run_id}"
        )
    if status == "ready" and stage == "cases":
        return f"{prefix} render --run-id {run_id}"
    if status == "ready_to_publish":
        return f"{prefix} publish --run-id {run_id}"
    return f"{prefix} status --run-id {run_id}"


def write_manifest(state: dict) -> None:
    directory = run_dir(state["run_id"])
    lines = [
        f"# AI Testgen Run: {state['run_id']}",
        "",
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
    for stage, artifacts in ARTIFACTS.items():
        for artifact in artifacts:
            path = directory / artifact
            if path.exists():
                kind = "dir" if path.is_dir() else "file"
                lines.append(f"- `{artifact}` ({kind})")
    prd_md = state.get("prd_markdown")
    if prd_md and (directory / prd_md).exists():
        lines.append(f"- `{prd_md}` (file)")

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
