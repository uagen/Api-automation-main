"""健康检查冒烟用例。"""

from __future__ import annotations

import pytest

from api.settings import ApiSettings


@pytest.mark.api
@pytest.mark.smoke
def test_health(api_client, api_settings: ApiSettings):
    response = api_client.get(api_settings.health_path, raise_for_status=False)

    assert response.status_code == 200, (
        f"健康检查失败：GET {api_settings.base_url}/{api_settings.health_path} "
        f"-> {response.status_code} {response.text[:500]}"
    )
