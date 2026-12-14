"""业务用例模板。

默认跳过；设置 API_EXAMPLE_PATH 后启用。
复制本文件到 test_<domain>_business.py，按 PRD 替换接口、模型与断言。
"""

from __future__ import annotations

import pytest

from api.settings import get_settings
from api.utils.reporting import attach_response

pytestmark = [pytest.mark.api, pytest.mark.example]

settings = get_settings()


@pytest.mark.skipif(
    not settings.example_path,
    reason="未配置 API_EXAMPLE_PATH，业务用例模板跳过",
)
def test_example_get(api_client, api_settings):
    response = api_client.get(api_settings.example_path)
    attach_response(response, "GET example")

    assert response.status_code == 200
    payload = response.json()

    # 示例：替换为真实响应模型
    # from api.schemas.manual import Order
    # order = Order.model_validate(payload)
    # assert order.amount > 0
    assert payload is not None


@pytest.mark.skipif(
    not settings.example_path,
    reason="未配置 API_EXAMPLE_PATH，业务用例模板跳过",
)
def test_example_create_and_query(api_client, api_settings):
    """CRUD 模板：创建后查询，验证数据一致。

    真实项目中请使用唯一测试数据，并在结束时清理。
    这里保留为示例，默认不会访问写接口。
    """
    pytest.skip("复制本用例后，按真实接口实现创建/查询/清理逻辑")
