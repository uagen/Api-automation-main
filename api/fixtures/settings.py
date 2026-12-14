"""配置 fixture。"""

from __future__ import annotations

import pytest

from api.settings import ApiSettings, get_settings


@pytest.fixture(scope="session")
def api_settings() -> ApiSettings:
    return get_settings()
