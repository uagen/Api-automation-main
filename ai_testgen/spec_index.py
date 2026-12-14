"""OpenAPI/Swagger 解析与 operation catalog 构建。"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import yaml
from openapi_spec_validator import validate

from ai_testgen.prd_loader import resolve_input_path
from ai_testgen.state import PATHS, TestgenError

HTTP_METHODS = ["get", "post", "put", "patch", "delete", "head", "options", "trace"]
SAFE_METHODS = {"get", "head", "options"}


def parse_spec_text(text: str, suffix: str = "") -> dict:
    suffix = suffix.lower()
    if suffix == ".json":
        spec = json.loads(text)
    elif suffix in {".yaml", ".yml"}:
        spec = yaml.safe_load(text)
    else:
        try:
            spec = json.loads(text)
        except json.JSONDecodeError:
            spec = yaml.safe_load(text)
    if not isinstance(spec, dict):
        raise TestgenError("OpenAPI 文档顶层必须是对象")
    return spec


def load_spec(source: str) -> tuple[dict, str]:
    """加载并校验 OpenAPI，返回 (spec, canonical_source)。"""
    if source.startswith(("http://", "https://")):
        try:
            response = httpx.get(source, timeout=30, follow_redirects=True)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise TestgenError(f"下载 OpenAPI 失败：{type(exc).__name__}: {exc}") from exc
        spec = parse_spec_text(response.text)
        canonical = source
    else:
        path = resolve_input_path(source)
        if not path.exists():
            raise TestgenError(f"OpenAPI 文件不存在：{path}")
        spec = parse_spec_text(path.read_text(encoding="utf-8-sig"), path.suffix)
        canonical = str(path)

    try:
        validate(spec)
    except Exception as exc:  # noqa: BLE001
        raise TestgenError(
            f"OpenAPI 校验失败：{type(exc).__name__}: {str(exc)[:800]}"
        ) from exc
    return spec, canonical


def _resolve_pointer(root, ref: str):
    if not ref.startswith("#/"):
        return None
    node = root
    for raw_part in ref[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, list):
            node = node[int(part)]
        elif isinstance(node, dict):
            node = node[part]
        else:
            return None
    return node


def resolve_refs(node, root, seen: frozenset[str] = frozenset()):
    """解析文档内 $ref（#/...），外部引用保持原样并标记。"""
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str):
            if not ref.startswith("#/"):
                return {"$ref": ref, "_unresolved": "external ref"}
            if ref in seen:
                return {"$ref": ref, "_unresolved": "circular ref"}
            target = _resolve_pointer(root, ref)
            if target is None:
                return {"$ref": ref, "_unresolved": "invalid ref"}
            resolved = resolve_refs(target, root, seen | {ref})
            extra = {k: v for k, v in node.items() if k != "$ref"}
            if extra and isinstance(resolved, dict):
                merged = dict(resolved)
                merged.update(resolve_refs(extra, root, seen))
                return merged
            return resolved
        return {key: resolve_refs(value, root, seen) for key, value in node.items()}
    if isinstance(node, list):
        return [resolve_refs(item, root, seen) for item in node]
    return node


def _merge_parameters(path_params, op_params, spec) -> list[dict]:
    merged: dict[tuple[str, str], dict] = {}
    order: list[tuple[str, str]] = []
    for raw in list(path_params or []) + list(op_params or []):
        param = resolve_refs(raw, spec)
        if not isinstance(param, dict) or not param.get("name"):
            continue
        key = (str(param.get("name")), str(param.get("in", "query")))
        if key not in merged:
            order.append(key)
        merged[key] = param
    result = []
    for key in order:
        param = merged[key]
        location = str(param.get("in", "query"))
        result.append(
            {
                "name": str(param.get("name")),
                "in": location,
                "required": bool(param.get("required", location == "path")),
                "description": param.get("description", ""),
                "schema": param.get("schema", {}),
                "example": param.get("example"),
            }
        )
    return result


def _extract_request_body(op: dict, parameters: list[dict], spec: dict):
    raw = op.get("requestBody")
    if isinstance(raw, dict):
        raw = resolve_refs(raw, spec)
        content: dict[str, dict] = {}
        for media_type, media in (raw.get("content") or {}).items():
            content[str(media_type)] = {
                "schema": resolve_refs(media.get("schema", {}), spec)
            }
        return {
            "required": bool(raw.get("required", False)),
            "content": content,
        }

    # Swagger 2.0: body 参数
    body_params = [p for p in parameters if p.get("in") == "body"]
    if body_params:
        body_param = next(
            (p for p in (op.get("parameters") or []) if isinstance(p, dict) and p.get("in") == "body"),
            None,
        )
        schema = resolve_refs(body_param.get("schema", {}), spec) if body_param else {}
        consumes = op.get("consumes") or spec.get("consumes") or ["application/json"]
        content = {str(media): {"schema": schema} for media in consumes}
        return {
            "required": bool(body_param.get("required", False)) if body_param else False,
            "content": content,
        }
    return None


def _extract_responses(op: dict, spec: dict) -> dict:
    responses: dict[str, dict] = {}
    produces = op.get("produces") or spec.get("produces") or ["application/json"]
    for status, raw in (op.get("responses") or {}).items():
        response = resolve_refs(raw, spec)
        if not isinstance(response, dict):
            continue
        content: dict[str, dict] = {}
        for media_type, media in (response.get("content") or {}).items():
            content[str(media_type)] = {
                "schema": resolve_refs(media.get("schema", {}), spec)
            }
        # Swagger 2.0 响应直接有 schema
        if "schema" in response:
            for media in produces:
                content.setdefault(
                    str(media),
                    {"schema": resolve_refs(response.get("schema", {}), spec)},
                )
        responses[str(status)] = {
            "description": response.get("description", ""),
            "content": content,
        }
    return responses


def _security_schemes(spec: dict) -> dict:
    components = spec.get("components") or {}
    if isinstance(components, dict) and components.get("securitySchemes"):
        return resolve_refs(components["securitySchemes"], spec)
    return resolve_refs(spec.get("securityDefinitions") or {}, spec)


def _servers(spec: dict) -> list:
    if spec.get("servers"):
        return spec["servers"]
    host = spec.get("host")
    if host:
        schemes = spec.get("schemes") or ["https"]
        base_path = spec.get("basePath") or ""
        return [{"url": f"{scheme}://{host}{base_path}"} for scheme in schemes]
    return []


def _fallback_operation_id(method: str, path: str) -> str:
    cleaned = path.strip("/").replace("/", "_").replace("{", "").replace("}", "")
    return f"{method}_{cleaned or 'root'}"


def extract_operations(spec: dict) -> list[dict]:
    operations: list[dict] = []
    seen_ids: dict[str, str] = {}
    global_security = spec.get("security")
    for path, raw_path_item in (spec.get("paths") or {}).items():
        if not isinstance(raw_path_item, dict):
            continue
        path_item = resolve_refs(raw_path_item, spec)
        path_level_params = path_item.get("parameters") or []

        for method in HTTP_METHODS:
            raw_op = path_item.get(method)
            if not isinstance(raw_op, dict):
                continue
            op = resolve_refs(raw_op, spec)
            operation_id = str(
                op.get("operationId") or _fallback_operation_id(method, path)
            )
            if operation_id in seen_ids:
                raise TestgenError(
                    f"operationId 重复：{operation_id} "
                    f"({method.upper()} {path} 与 {seen_ids[operation_id]})"
                )
            seen_ids[operation_id] = f"{method.upper()} {path}"

            parameters = _merge_parameters(path_level_params, op.get("parameters"), spec)
            request_body = _extract_request_body(op, parameters, spec)
            if request_body is not None:
                parameters = [p for p in parameters if p.get("in") != "body"]
            security = op.get("security", global_security)

            operations.append(
                {
                    "operation_id": operation_id,
                    "has_operation_id": bool(op.get("operationId")),
                    "method": method.upper(),
                    "path": str(path),
                    "summary": op.get("summary", ""),
                    "description": op.get("description", ""),
                    "tags": [str(tag) for tag in (op.get("tags") or [])],
                    "deprecated": bool(op.get("deprecated", False)),
                    "destructive": method not in SAFE_METHODS,
                    "parameters": parameters,
                    "request_body": request_body,
                    "responses": _extract_responses(op, spec),
                    "security": security,
                }
            )
    return operations


def build_catalog(spec: dict) -> dict:
    operations = extract_operations(spec)
    info = spec.get("info") if isinstance(spec.get("info"), dict) else {}
    return {
        "title": info.get("title", ""),
        "description": info.get("description", ""),
        "version": info.get("version", ""),
        "openapi_version": spec.get("openapi") or spec.get("swagger") or "",
        "servers": _servers(spec),
        "security_schemes": _security_schemes(spec),
        "operation_count": len(operations),
        "write_operation_count": sum(1 for op in operations if op["destructive"]),
        "operations": operations,
    }


def write_summary(catalog: dict, output: Path, swagger_source: str) -> None:
    lines = [
        f"# OpenAPI Operation Catalog: {catalog.get('title', '')}",
        "",
        f"- 来源：{swagger_source}",
        f"- OpenAPI/Swagger 版本：{catalog.get('openapi_version', '')}",
        f"- 接口总数：{catalog.get('operation_count', 0)}",
        f"- 写操作（非 GET/HEAD/OPTIONS）：{catalog.get('write_operation_count', 0)}",
        f"- 鉴权方案：{', '.join(catalog.get('security_schemes', {}).keys()) or '未声明'}",
        "",
        "## 接口清单",
        "",
        "| operationId | 方法 | 路径 | 写操作 | 摘要 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for op in catalog.get("operations", []):
        summary = str(op.get("summary", "") or "").replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| `{op['operation_id']}` | {op['method']} | `{op['path']}` | "
            f"{'是' if op['destructive'] else '否'} | {summary} |"
        )
    if not catalog.get("operations"):
        lines.append("| - | - | - | - | 未解析到接口 |")
    lines.append("")
    output.write_text("\n".join(lines), encoding="utf-8")


def write_catalog_files(catalog: dict, run_dir: Path, swagger_source: str) -> tuple[Path, Path]:
    catalog_path = run_dir / PATHS["catalog"]
    summary_path = run_dir / PATHS["summary"]
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    write_summary(catalog, summary_path, swagger_source)
    return catalog_path, summary_path
