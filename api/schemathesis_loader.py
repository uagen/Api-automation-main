"""加载 OpenAPI 文档并应用运行配置。"""

from __future__ import annotations

import schemathesis

from api.settings import ApiSettings


def load_schema(settings: ApiSettings):
    """返回 (schema, error)。

    - URL 优先，其次本地文件。
    - 本地文件必须显式提供 API_BASE_URL，否则 Schemathesis 无法确定请求地址。
    - 加载失败不抛出，由调用方决定 skip 还是 fail。
    """
    if (
        not settings.openapi_url
        and settings.openapi_path is not None
        and not settings.openapi_path.exists()
    ):
        return None, f"OpenAPI 文件不存在：{settings.openapi_path}"

    source = settings.openapi_source
    if not source:
        return None, "未配置 OpenAPI 文档（API_OPENAPI_URL 或 API_OPENAPI_PATH）"

    if not settings.base_url:
        return None, "未配置 API_BASE_URL"

    try:
        if source.startswith(("http://", "https://")):
            schema = schemathesis.openapi.from_url(source)
        else:
            schema = schemathesis.openapi.from_path(source)

        schema.config.update(
            base_url=settings.base_url,
            tls_verify=settings.verify_tls,
            request_timeout=settings.timeout,
        )
        return schema, None
    except Exception as exc:  # noqa: BLE001 - 收集阶段需要把错误转成 skip 原因
        return None, f"{type(exc).__name__}: {exc}"
