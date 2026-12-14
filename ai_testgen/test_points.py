"""测试点加载、Schema 校验与接口一致性校验。"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from ai_testgen.state import TestgenError

SCHEMA_PATH = Path(__file__).with_name("schemas") / "test_points.schema.json"


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def load_points(path: Path) -> dict:
    if not path.exists():
        raise TestgenError(f"测试点文件不存在：{path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise TestgenError(f"YAML 解析失败：{exc}") from exc
    if not isinstance(data, dict):
        raise TestgenError("测试点文件顶层必须是对象，且包含 test_points 列表")
    return data


def _normalize_statuses(status) -> list:
    if isinstance(status, list):
        return status
    return [status]


def validate_points(
    points_doc: dict,
    catalog: dict,
    run_id: str | None = None,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    validator = Draft202012Validator(load_schema())
    for error in sorted(validator.iter_errors(points_doc), key=lambda e: list(e.path)):
        path = ".".join(str(part) for part in error.path) or "<root>"
        errors.append(f"schema[{path}]: {error.message}")

    if not isinstance(points_doc, dict):
        return errors, warnings

    if run_id and points_doc.get("run_id") and points_doc["run_id"] != run_id:
        errors.append(
            f"run_id 不一致：文件={points_doc['run_id']!r}，当前 run={run_id!r}"
        )

    test_points = points_doc.get("test_points")
    if not isinstance(test_points, list):
        return errors, warnings

    operation_map = {
        op["operation_id"]: op for op in catalog.get("operations", [])
    }

    for index, point in enumerate(test_points):
        if not isinstance(point, dict):
            continue
        requirement_id = str(point.get("requirement_id", ""))
        operation_id = str(point.get("operation_id", ""))
        label = f"test_points[{index}] ({requirement_id} -> {operation_id})"
        operation = operation_map.get(operation_id)
        if operation is None:
            errors.append(f"{label}: operation_id 不在 01-operations.json 中")
            continue

        if point.get("method") and str(point["method"]).upper() != operation["method"]:
            errors.append(
                f"{label}: method={point['method']} 与 spec 不一致（spec={operation['method']}）"
            )
        if point.get("path") and point["path"] != operation["path"]:
            errors.append(
                f"{label}: path={point['path']} 与 spec 不一致（spec={operation['path']}）"
            )

        if operation["destructive"] and point.get("destructive") is not True:
            errors.append(
                f"{label}: {operation['method']} {operation['path']} 属于写操作，"
                "必须 destructive=true"
            )
        if point.get("destructive") is True and not operation["destructive"]:
            warnings.append(f"{label}: 只读接口被标记为 destructive=true")

        request = point.get("request") if isinstance(point.get("request"), dict) else {}
        path_params = request.get("path_params") if isinstance(request.get("path_params"), dict) else {}
        query = request.get("query") if isinstance(request.get("query"), dict) else {}
        headers = request.get("headers") if isinstance(request.get("headers"), dict) else {}
        body = request.get("body")

        expected = point.get("expected") if isinstance(point.get("expected"), dict) else {}
        expected_statuses = _normalize_statuses(expected.get("status"))
        is_negative = (
            point.get("type") in {"negative", "boundary"}
            and bool(expected_statuses)
            and all(
                isinstance(status, int) and 400 <= status < 500
                for status in expected_statuses
            )
        )

        expected_path_params = re.findall(r"\{([^{}]+)\}", operation["path"])
        missing_path = [name for name in expected_path_params if name not in path_params]
        if missing_path:
            errors.append(f"{label}: 缺少 path_params: {missing_path}")
        unknown_path = [name for name in path_params if name not in expected_path_params]
        if unknown_path:
            warnings.append(f"{label}: 多余的 path_params: {unknown_path}")

        header_names = {name.lower() for name in headers}
        for param in operation.get("parameters", []):
            name = param.get("name")
            location = param.get("in")
            if not param.get("required"):
                continue
            if location == "query" and name not in query:
                if is_negative:
                    warnings.append(
                        f"{label}: 负向用例故意缺少必填 query 参数 {name}"
                    )
                else:
                    errors.append(f"{label}: 缺少必填 query 参数 {name}")
            elif location == "header" and str(name).lower() not in header_names:
                warnings.append(f"{label}: 缺少必填 header {name}（可能由鉴权 fixture 提供）")

        known_query = {
            param["name"]
            for param in operation.get("parameters", [])
            if param.get("in") == "query"
        }
        for name in query:
            if name not in known_query:
                warnings.append(f"{label}: query 参数 {name} 未在 spec 中声明")

        request_body = operation.get("request_body")
        if body not in (None, {}, []):
            if not request_body:
                errors.append(f"{label}: spec 未定义 requestBody，但提供了 request.body")
            else:
                content = request_body.get("content") or {}
                schema_entry = None
                for media_type in ("application/json", "application/*+json"):
                    if media_type in content:
                        schema_entry = content[media_type]
                        break
                if schema_entry is None and content:
                    schema_entry = next(iter(content.values()))
                schema = (schema_entry or {}).get("schema", {})
                if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
                    properties = schema["properties"]
                    if isinstance(body, dict):
                        missing_required = [
                            name
                            for name in schema.get("required", [])
                            if name not in body
                        ]
                        if missing_required:
                            if is_negative:
                                warnings.append(
                                    f"{label}: 负向用例故意缺少必填 body 字段 {missing_required}"
                                )
                            else:
                                errors.append(
                                    f"{label}: 缺少必填 body 字段 {missing_required}"
                                )
                        for name in body:
                            if name in properties:
                                continue
                            if schema.get("additionalProperties") is False:
                                if is_negative:
                                    warnings.append(
                                        f"{label}: 负向用例包含未定义 body 字段 {name}"
                                    )
                                else:
                                    errors.append(
                                        f"{label}: body 字段 {name} 未在 spec 中定义，"
                                        "且 additionalProperties=false"
                                    )
                            else:
                                warnings.append(
                                    f"{label}: body 字段 {name} 未在 spec properties 中声明"
                                )
        elif request_body and request_body.get("required"):
            warnings.append(f"{label}: spec 要求 requestBody，但未提供 body")

        expected = point.get("expected") if isinstance(point.get("expected"), dict) else {}
        documented_statuses = {str(key) for key in (operation.get("responses") or {}).keys()}
        for status in expected_statuses:
            if status is None:
                continue
            if str(status) not in documented_statuses and "default" not in documented_statuses:
                errors.append(
                    f"{label}: 预期状态码 {status} 未在 spec responses 中声明"
                    f"（已声明：{sorted(documented_statuses)}）"
                )

        has_body_expectation = expected.get("body") not in (None, {}, [])
        has_assertions = bool(expected.get("assertions"))
        if not has_body_expectation and not has_assertions:
            warnings.append(
                f"{label}: expected 没有 body/assertions，建议补充预期"
                "或将 needs_human_review 设为 true"
            )

    return errors, warnings


def write_validation_report(
    path: Path,
    points_doc: dict,
    errors: list[str],
    warnings: list[str],
) -> None:
    points = points_doc.get("test_points") if isinstance(points_doc, dict) else None
    count = len(points) if isinstance(points, list) else 0
    lines = [
        "# 测试点校验报告",
        "",
        f"- 测试点数量：{count}",
        f"- 错误：{len(errors)}",
        f"- 警告：{len(warnings)}",
        f"- 结果：{'PASS' if not errors else 'FAIL'}",
        "",
        "## 错误",
        "",
    ]
    lines.extend(f"- {item}" for item in errors) if errors else lines.append("- 无")
    lines.extend(["", "## 警告", ""])
    lines.extend(f"- {item}" for item in warnings) if warnings else lines.append("- 无")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
