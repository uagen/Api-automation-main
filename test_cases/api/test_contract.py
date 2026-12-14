"""OpenAPI 契约测试。

默认只对 GET 接口生成用例；写操作必须显式打开 API_ALLOW_WRITE_OPERATIONS。
"""

from __future__ import annotations

import pytest
from hypothesis import settings as hypothesis_settings

from api.schemathesis_loader import load_schema
from api.settings import get_settings

pytestmark = [pytest.mark.api, pytest.mark.contract]

settings = get_settings()
schema, load_error = load_schema(settings)


if schema is not None:
    @schema.include(method="GET").parametrize()
    @hypothesis_settings(
        max_examples=settings.contract_max_examples,
        deadline=None,
    )
    def test_get_contract(case, auth_headers):
        case.call_and_validate(headers=auth_headers)
else:
    @pytest.mark.skip(reason=f"契约测试未启用：{load_error}")
    def test_get_contract():
        pass


if schema is not None and settings.allow_write_operations:
    @pytest.mark.destructive
    @schema.include(method=["POST", "PUT", "PATCH", "DELETE"]).parametrize()
    @hypothesis_settings(
        max_examples=settings.contract_max_examples,
        deadline=None,
    )
    def test_write_contract(case, auth_headers):
        case.call_and_validate(headers=auth_headers)
else:
    @pytest.mark.skip(
        reason="写操作契约默认关闭；确认使用隔离环境后设置 "
        "API_ALLOW_WRITE_OPERATIONS=true"
    )
    def test_write_contract():
        pass
