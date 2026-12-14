"""ai_testgen 命令行入口。"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

from ai_testgen.prd_loader import load_prd, resolve_input_path
from ai_testgen.render import render_cases
from ai_testgen.spec_index import build_catalog, load_spec, write_catalog_files
from ai_testgen.state import (
    ROOT,
    TestgenError,
    approve,
    append_history,
    create_run,
    load_state,
    next_action,
    reject,
    require_approved,
    reset_downstream,
    resolve_run_id,
    run_dir,
    save_state,
    set_waiting_review,
    update_latest,
)
from ai_testgen.test_points import (
    load_points,
    validate_points,
    write_validation_report,
)
from ai_testgen.validators import validate_generated

PROMPTS_DIR = ROOT / "prompts"
GENERATED_PUBLISH_DIR = ROOT / "test_cases" / "api" / "generated"


def _add_run_id(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--run-id",
        default=None,
        help="run 编号；不传时使用最新的 run",
    )


def _print_next(state: dict) -> None:
    print()
    print(f"当前阶段: {state.get('current_stage')} / 状态: {state.get('status')}")
    print(f"下一步: {next_action(state)}")


def cmd_init(args: argparse.Namespace) -> int:
    prd_path = resolve_input_path(args.prd)
    if not prd_path.exists():
        raise TestgenError(f"需求文档不存在：{prd_path}")
    prd_text = load_prd(prd_path)

    run_id = args.run_id or datetime.now().strftime("%Y%m%d-%H%M%S")
    title = args.title or prd_path.stem
    state = create_run(
        run_id=run_id,
        title=title,
        swagger_source=args.swagger,
        prd_source=str(prd_path),
    )
    directory = run_dir(state["run_id"])
    (directory / state["prd_markdown"]).write_text(prd_text, encoding="utf-8")
    append_history(
        state,
        "prd_loaded",
        f"chars={len(prd_text)}; markdown={state['prd_markdown']}",
    )
    save_state(state)
    update_latest(state["run_id"])

    print(f"[OK] 创建 run: {state['run_id']}")
    print(f"[OK] 需求文档已转换: {directory / state['prd_markdown']} ({len(prd_text)} 字符)")
    print(f"[OK] Swagger 来源: {args.swagger}")
    _print_next(state)
    return 0


def cmd_spec(args: argparse.Namespace) -> int:
    state = load_state(args.run_id)
    swagger_source = state.get("swagger_source")
    if not swagger_source:
        raise TestgenError("state.json 中没有 swagger_source")
    spec, canonical = load_spec(swagger_source)
    catalog = build_catalog(spec)
    directory = run_dir(state["run_id"])
    catalog_path, summary_path = write_catalog_files(catalog, directory, canonical)

    state["swagger_canonical"] = canonical
    reset_downstream(state, "spec")
    append_history(
        state,
        "spec_parsed",
        f"operations={catalog['operation_count']}; write={catalog['write_operation_count']}",
    )
    set_waiting_review(state, "spec")
    save_state(state)

    print(f"[OK] 接口目录已生成: {catalog_path}")
    print(f"[OK] 接口摘要已生成: {summary_path}")
    print(
        f"[INFO] 接口总数={catalog['operation_count']}，"
        f"写操作={catalog['write_operation_count']}"
    )
    _print_next(state)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    state = load_state(args.run_id)
    if args.json:
        payload = dict(state)
        payload["next_action"] = next_action(state)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"run_id: {state['run_id']}")
    print(f"title: {state.get('title')}")
    print(f"current_stage: {state.get('current_stage')}")
    print(f"status: {state.get('status')}")
    print(f"validation_passed: {state.get('validation_passed')}")
    approved = state.get("approved", {})
    if approved:
        print("approved:")
        for stage, info in approved.items():
            note = info.get("note", "")
            print(f"  - {stage}: {info.get('at')} {note}".rstrip())
    else:
        print("approved: 无")
    directory = run_dir(state["run_id"])
    print("artifacts:")
    for artifact in [
        state.get("prd_markdown"),
        "01-operations.json",
        "01-operations-summary.md",
        "02-test-points.yaml",
        "02-test-points.validation.md",
        "03-generated",
        "04-validation.md",
        "manifest.md",
    ]:
        if artifact and (directory / artifact).exists():
            print(f"  - {directory / artifact}")
    print(f"next: {next_action(state)}")
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    state = approve(args.run_id, args.stage, args.note)
    print(f"[OK] 已批准阶段: {args.stage}")
    _print_next(state)
    return 0


def cmd_reject(args: argparse.Namespace) -> int:
    state = reject(args.run_id, args.stage, args.note)
    print(f"[OK] 已退回阶段: {args.stage}，后续阶段的审批已清除")
    _print_next(state)
    return 0


def cmd_points(args: argparse.Namespace) -> int:
    state = load_state(args.run_id)
    require_approved(state, "spec")
    directory = run_dir(state["run_id"])

    if args.file:
        points_path = resolve_input_path(args.file)
    else:
        points_path = directory / "02-test-points.yaml"

    if not points_path.exists():
        print(
            f"[WAIT] 未找到测试点文件: {points_path}\n"
            f"请让 agent 阅读 {PROMPTS_DIR / '02-test-points.md'}，"
            f"结合 {directory / '00-prd.md'} 和 {directory / '01-operations.json'} "
            f"生成该文件，然后重新执行: python -m ai_testgen points --run-id {state['run_id']}"
        )
        return 1

    catalog = json.loads((directory / "01-operations.json").read_text(encoding="utf-8"))
    points_doc = load_points(points_path)
    reset_downstream(state, "points")
    errors, warnings = validate_points(points_doc, catalog, run_id=state["run_id"])
    report_path = directory / "02-test-points.validation.md"
    write_validation_report(report_path, points_doc, errors, warnings)

    count = len(points_doc.get("test_points", []))
    print(f"[INFO] 测试点数量={count}，错误={len(errors)}，警告={len(warnings)}")
    print(f"[INFO] 校验报告: {report_path}")

    if errors:
        for item in errors:
            print(f"[ERROR] {item}")
        for item in warnings:
            print(f"[WARN] {item}")
        state["current_stage"] = "points"
        state["status"] = "needs_changes"
        append_history(state, "points_failed", f"errors={len(errors)}; warnings={len(warnings)}")
        save_state(state)
        _print_next(state)
        return 1

    for item in warnings:
        print(f"[WARN] {item}")
    append_history(state, "points_validated", f"count={count}; warnings={len(warnings)}")
    set_waiting_review(state, "points")
    save_state(state)
    _print_next(state)
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    state = load_state(args.run_id)
    require_approved(state, "points")
    directory = run_dir(state["run_id"])
    catalog = json.loads((directory / "01-operations.json").read_text(encoding="utf-8"))
    points_doc = load_points(directory / "02-test-points.yaml")

    files = render_cases(points_doc, catalog, directory)
    reset_downstream(state, "cases")
    set_waiting_review(state, "cases")
    append_history(state, "render", f"files={len(files)}")
    save_state(state)

    print(f"[OK] 已生成 {len(files)} 个 pytest 草稿文件:")
    for path in files:
        print(f"  - {path}")
    print(f"[OK] 追溯矩阵: {directory / '03-generated' / 'traceability.md'}")
    print(
        "[INFO] 请人工评审并补充断言，然后执行 validate；"
        "生成的用例默认带 generated 标记，不会自动执行。"
    )
    _print_next(state)
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    state = load_state(args.run_id)
    require_approved(state, "points")
    directory = run_dir(state["run_id"])
    catalog = json.loads((directory / "01-operations.json").read_text(encoding="utf-8"))
    points_doc = load_points(directory / "02-test-points.yaml")

    result = validate_generated(directory, points_doc, catalog)
    state["validation_passed"] = result["passed"]
    if not result["passed"]:
        state.get("approved", {}).pop("cases", None)
        if state.get("current_stage") == "publish":
            state["current_stage"] = "cases"
        state["status"] = "needs_changes"
    else:
        if state.get("current_stage") != "publish":
            set_waiting_review(state, "cases")
    append_history(
        state,
        "validate",
        f"passed={result['passed']}; checks={len(result['checks'])}",
    )
    save_state(state)

    print(f"[{'PASS' if result['passed'] else 'FAIL'}] 校验报告: {result['report_path']}")
    for check in result["checks"]:
        print(f"  [{'PASS' if check['passed'] else 'FAIL'}] {check['name']}")
    _print_next(state)
    return 0 if result["passed"] else 1


def cmd_publish(args: argparse.Namespace) -> int:
    state = load_state(args.run_id)
    for stage in ("spec", "points", "cases"):
        require_approved(state, stage)
    if not state.get("validation_passed"):
        raise TestgenError("validation_passed=false，请先运行 python -m ai_testgen validate")

    directory = run_dir(state["run_id"])
    source_dir = directory / "03-generated"
    if not source_dir.exists():
        raise TestgenError("03-generated 不存在，请先运行 render")
    files = sorted(source_dir.glob("*.py")) + [
        path for path in [source_dir / "traceability.md"] if path.exists()
    ]
    if not any(path.suffix == ".py" for path in files):
        raise TestgenError("03-generated 中没有可发布的 .py 文件")

    GENERATED_PUBLISH_DIR.mkdir(parents=True, exist_ok=True)
    init_file = GENERATED_PUBLISH_DIR / "__init__.py"
    if not init_file.exists():
        init_file.write_text("", encoding="utf-8")

    published: list[str] = []
    for path in files:
        target = GENERATED_PUBLISH_DIR / path.name
        shutil.copy2(path, target)
        published.append(str(target))

    state["current_stage"] = "published"
    state["status"] = "published"
    append_history(state, "publish", f"files={len(published)}")
    save_state(state)

    print(f"[OK] 已发布 {len(published)} 个文件到 {GENERATED_PUBLISH_DIR}:")
    for item in published:
        print(f"  - {item}")
    print("[INFO] 生成用例默认跳过；评审后设置 RUN_GENERATED_TESTS=true 运行。")
    _print_next(state)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m ai_testgen",
        description="跨 agent 的接口测试生成流水线（解析 -> 测试点 -> 草稿 -> 校验 -> 发布）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    init_parser = sub.add_parser("init", help="创建 run 并导入需求文档")
    init_parser.add_argument("--swagger", required=True, help="Swagger/OpenAPI URL 或文件路径")
    init_parser.add_argument("--prd", required=True, help="需求文档路径（md/txt/docx/pdf）")
    init_parser.add_argument("--title", default="", help="run 标题")
    _add_run_id(init_parser)
    init_parser.set_defaults(func=cmd_init)

    spec_parser = sub.add_parser("spec", help="解析 OpenAPI，生成接口 catalog")
    _add_run_id(spec_parser)
    spec_parser.set_defaults(func=cmd_spec)

    status_parser = sub.add_parser("status", help="查看当前阶段与下一步")
    status_parser.add_argument("--json", action="store_true", help="输出 JSON")
    _add_run_id(status_parser)
    status_parser.set_defaults(func=cmd_status)

    approve_parser = sub.add_parser("approve", help="人工审批通过当前阶段")
    approve_parser.add_argument("--stage", required=True, choices=["spec", "points", "cases"])
    approve_parser.add_argument("--note", default="", help="审批备注")
    _add_run_id(approve_parser)
    approve_parser.set_defaults(func=cmd_approve)

    reject_parser = sub.add_parser("reject", help="退回当前阶段并清除后续审批")
    reject_parser.add_argument("--stage", required=True, choices=["spec", "points", "cases"])
    reject_parser.add_argument("--note", default="", help="退回原因")
    _add_run_id(reject_parser)
    reject_parser.set_defaults(func=cmd_reject)

    points_parser = sub.add_parser("points", help="校验测试点文件（由 agent 生成）")
    points_parser.add_argument("--file", default="", help="测试点文件路径，默认 run 目录下的 02-test-points.yaml")
    _add_run_id(points_parser)
    points_parser.set_defaults(func=cmd_points)

    render_parser = sub.add_parser("render", help="把测试点渲染为 pytest 草稿")
    _add_run_id(render_parser)
    render_parser.set_defaults(func=cmd_render)

    validate_parser = sub.add_parser("validate", help="校验生成代码与测试点安全规则")
    _add_run_id(validate_parser)
    validate_parser.set_defaults(func=cmd_validate)

    publish_parser = sub.add_parser("publish", help="把审核通过的用例发布到 test_cases/api/generated")
    _add_run_id(publish_parser)
    publish_parser.set_defaults(func=cmd_publish)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except TestgenError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("[ABORT] 用户中止", file=sys.stderr)
        return 130
