"""登录与鉴权 fixture。"""

from __future__ import annotations

import httpx
import pytest

from api.settings import ApiSettings


def _extract_json_path(data, path: str):
    """按点号路径取值，支持列表下标，例如 data.items.0.token。"""
    value = data
    for part in path.split("."):
        if part == "":
            continue
        if isinstance(value, list):
            try:
                value = value[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(value, dict):
            value = value.get(part)
        else:
            return None
    return value


@pytest.fixture(scope="session")
def api_token(api_settings: ApiSettings) -> str | None:
    """获取 token：优先 API_TOKEN，其次登录接口；都未配置时返回 None。"""
    if api_settings.token:
        return api_settings.token

    if not api_settings.base_url or not api_settings.login_configured:
        return None

    payload = {
        api_settings.login_username_field: api_settings.login_username,
        api_settings.login_password_field: api_settings.login_password,
    }
    with httpx.Client(
        base_url=api_settings.base_url.rstrip("/") + "/",
        timeout=api_settings.timeout,
        verify=api_settings.verify_tls,
        follow_redirects=True,
    ) as client:
        response = client.request(
            api_settings.login_method,
            api_settings.login_path,
            json=payload,
        )
        response.raise_for_status()
        payload_json = response.json()

    token = _extract_json_path(payload_json, api_settings.token_json_path)
    if not token:
        raise RuntimeError(
            "登录成功但未取到 token，请检查 API_TOKEN_JSON_PATH="
            f"{api_settings.token_json_path}"
        )
    return str(token)


@pytest.fixture(scope="session")
def auth_headers(api_token: str | None) -> dict[str, str]:
    if not api_token:
        return {}
    return {"Authorization": f"Bearer {api_token}"}
