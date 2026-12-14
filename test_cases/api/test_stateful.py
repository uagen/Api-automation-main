"""状态流转测试（Schemathesis stateful）。

默认关闭；设置 API_ENABLE_STATEFUL=true 后启用。
状态机会生成写操作，只能在隔离测试环境使用。
鉴权当前只读取 API_TOKEN，不在这里执行登录，避免收集阶段产生副作用。
"""

from __future__ import annotations

import pytest

from api.schemathesis_loader import load_schema
from api.settings import get_settings

pytestmark = [pytest.mark.api, pytest.mark.stateful, pytest.mark.destructive]

settings = get_settings()
schema, load_error = load_schema(settings)


if not settings.enable_stateful:
    @pytest.mark.skip(reason="状态流转默认关闭；设置 API_ENABLE_STATEFUL=true 后启用")
    def test_stateful_disabled():
        pass
elif schema is None:
    @pytest.mark.skip(reason=f"状态流转未启用：{load_error}")
    def test_stateful_not_configured():
        pass
else:
    if settings.token:
        schema.config.update(headers={"Authorization": f"Bearer {settings.token}"})

    APIWorkflow = schema.as_state_machine()

    class TestApiWorkflow(APIWorkflow.TestCase):
        """由 OpenAPI 推断的状态流转测试。"""
