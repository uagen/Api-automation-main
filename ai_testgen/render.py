"""把审核后的测试点渲染为 pytest 草稿。"""

from __future__ import annotations

import hashlib
import pprint
import re
import shutil
from pathlib import Path
from urllib.parse import quote

from jinja2 import Environment, FileSystemLoader

from ai_testgen.state import PATHS, TestgenError

TEMPLATE_DIR = Path(__file__).with_name("templates")


def _safe_docstring(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace('"""', '\\"\\"\\"')


def _slug(value: str, max_length: int = 60) -> str:
    slug = re.sub(r"[^0-9A-Za-z_]+", "_", str(value)).strip("_")
    if not slug:
        slug = "item"
    if len(slug) > max_length:
        digest = hashlib.md5(str(value).encode("utf-8")).hexdigest()[:8]
        slug = f"{slug[: max_length - 9]}_{digest}"
    return slug


def _build_kwargs_block(kwargs: list[tuple[str, object]]) -> list[str]:
    lines: list[str] = []
    for label, value in kwargs:
        formatted = pprint.pformat(value, width=76, sort_dicts=False)
        func_lines = formatted.splitlines() or [repr(value)]
        if len(func_lines) == 1:
            lines.append(f"        {label}={func_lines[0]},")
        else:
            lines.append(f"        {label}={func_lines[0]}")
            for extra in func_lines[1:]:
                lines.append("        " + extra)
            lines[-1] += ","
    return lines


def _build_request_block(
    method: str,
    path: str,
    query: dict,
    headers: dict,
    body,
) -> str:
    kwargs: list[tuple[str, object]] = []
    if query:
        kwargs.append(("params", query))
    if headers:
        kwargs.append(("headers", headers))
    if body not in (None, {}, []):
        kwargs.append(("json", body))

    lines = [
        "    response = api_client.request(",
        f"        {method!r},",
        f"        {path!r},",
    ]
    lines.extend(_build_kwargs_block(kwargs))
    lines.append("        raise_for_status=False,")
    lines.append("    )")
    return "\n".join(lines)


def _build_test(
    index: int,
    point: dict,
    operation: dict,
) -> dict:
    requirement_id = str(point["requirement_id"])
    scenario = str(point["scenario"])
    method = str(point.get("method") or operation["method"]).upper()
    path_template = str(point.get("path") or operation["path"])
    request = point.get("request") or {}
    path_params = request.get("path_params") or {}
    query = request.get("query") or {}
    headers = request.get("headers") or {}
    body = request.get("body")

    path = path_template
    for name, value in path_params.items():
        path = path.replace("{" + name + "}", quote(str(value), safe=""))

    expected = point.get("expected") or {}
    status = expected.get("status")
    statuses = status if isinstance(status, list) else [status]

    needs_review = bool(point.get("needs_human_review", False))
    destructive = bool(point.get("destructive", False))

    decorators = ["@pytest.mark.api", "@pytest.mark.generated"]
    if destructive:
        decorators.append("@pytest.mark.destructive")
    if needs_review:
        decorators.append("@pytest.mark.needs_review")
        decorators.append(
            '@pytest.mark.skip(reason="needs_human_review: 需人工确认预期")'
        )
    decorators.append(f"@pytest.mark.requirement({requirement_id!r})")

    preconditions = point.get("preconditions") or []
    doc_lines = [
        f"[{requirement_id}] {scenario}",
        "",
        f"operation: {method} {path_template} (operationId={operation['operation_id']})",
        f"type: {point.get('type', '')}; priority: {point.get('priority', '')}",
    ]
    if preconditions:
        doc_lines.append("preconditions: " + "; ".join(str(item) for item in preconditions))
    if point.get("source"):
        doc_lines.append(f"source: {point['source']}")
    if point.get("notes"):
        doc_lines.append(f"notes: {point['notes']}")

    comment_lines: list[str] = []
    if expected.get("body") not in (None, {}, []):
        body_repr = pprint.pformat(expected["body"], width=88, sort_dicts=False)
        comment_lines.append("期望响应字段/结构：")
        comment_lines.extend(
            "  " + line for line in body_repr.splitlines()
        )
    for assertion in expected.get("assertions") or []:
        comment_lines.append(f"断言：{assertion}")
    if request.get("headers"):
        comment_lines.append("注意：已写入 headers，请确认不含真实密钥/生产 token")

    func_name = f"test_tp_{index + 1:03d}_{_slug(requirement_id, 30)}"

    return {
        "func_name": func_name,
        "decorators": decorators,
        "docstring": _safe_docstring("\n".join(doc_lines)),
        "request_block": _build_request_block(method, path, query, headers, body),
        "requirement_repr": repr(requirement_id),
        "status_list": repr(statuses),
        "comment_lines": [
            str(line).replace("\n", " ").replace("\r", " ") for line in comment_lines
        ],
    }


def render_cases(points_doc: dict, catalog: dict, run_dir: Path) -> list[Path]:
    if not isinstance(points_doc, dict) or not isinstance(points_doc.get("test_points"), list):
        raise TestgenError("测试点文件缺少 test_points 列表")

    operation_map = {op["operation_id"]: op for op in catalog.get("operations", [])}
    grouped: dict[str, list[tuple[int, dict]]] = {}
    order: list[str] = []
    for index, point in enumerate(points_doc["test_points"]):
        operation_id = point.get("operation_id")
        if operation_id not in operation_map:
            raise TestgenError(f"operation_id 不存在于 catalog：{operation_id}")
        if operation_id not in grouped:
            grouped[operation_id] = []
            order.append(operation_id)
        grouped[operation_id].append((index, point))

    output_dir = run_dir / PATHS["generated_dir"]
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
    )
    template = env.get_template("test_case.py.j2")

    generated: list[Path] = []
    trace_rows: list[str] = []
    for operation_id in order:
        operation = operation_map[operation_id]
        tests = [
            _build_test(index, point, operation)
            for index, point in grouped[operation_id]
        ]
        filename = f"test_{_slug(operation_id, 70)}.py"
        module_doc = _safe_docstring(
            f"AI 生成草稿（run {run_dir.name} / operationId {operation_id}）。"
            "默认跳过；人工评审通过并设置 RUN_GENERATED_TESTS=true 后运行。"
        )
        content = template.render(
            module_doc=module_doc,
            tests=tests,
        )
        output_path = output_dir / filename
        output_path.write_text(content, encoding="utf-8")
        generated.append(output_path)

        for (_index, point), test_meta in zip(grouped[operation_id], tests):
            scenario = str(point.get("scenario", "")).replace("|", "\\|").replace("\n", " ")
            trace_rows.append(
                "| `{req}` | `{op}` | {scenario} | {type} | {priority} | `{file}` | "
                "`{func}` | {destructive} | {review} |".format(
                    req=point.get("requirement_id", ""),
                    op=operation_id,
                    scenario=scenario,
                    type=point.get("type", ""),
                    priority=point.get("priority", ""),
                    file=filename,
                    func=test_meta["func_name"],
                    destructive="是" if point.get("destructive") else "否",
                    review="是" if point.get("needs_human_review") else "否",
                )
            )

    traceability = [
        "# 需求 -> 接口 -> 用例追溯矩阵",
        "",
        "| 需求编号 | operationId | 场景 | 类型 | 优先级 | 文件 | 函数 | destructive | needs_human_review |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        *trace_rows,
        "",
    ]
    (output_dir / "traceability.md").write_text(
        "\n".join(traceability), encoding="utf-8"
    )
    return generated
