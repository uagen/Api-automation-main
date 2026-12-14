"""API 测试配置加载。

优先级：环境变量 > config/environments/<env>.yaml > 内置默认值。
环境选择：API_ENV > TEST_ENV > dev。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)


def _as_bool(value, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value is not None and value.strip() != "":
            return value.strip()
    return default


def _resolve_path(value: str) -> Path | None:
    value = str(value or "").strip()
    if not value:
        return None
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


@dataclass(frozen=True)
class ApiSettings:
    env: str
    base_url: str
    openapi_url: str
    openapi_path: Path | None
    timeout: float
    verify_tls: bool
    health_path: str
    example_path: str
    login_path: str
    login_method: str
    login_username: str
    login_password: str
    login_username_field: str
    login_password_field: str
    token: str
    token_json_path: str
    contract_max_examples: int
    allow_write_operations: bool
    enable_stateful: bool

    @property
    def openapi_source(self) -> str | None:
        """返回可用的 OpenAPI 来源：URL 优先，其次本地文件。"""
        if self.openapi_url:
            return self.openapi_url
        if self.openapi_path and self.openapi_path.exists():
            return str(self.openapi_path)
        return None

    @property
    def login_configured(self) -> bool:
        return bool(self.login_path and self.login_username and self.login_password)

    @property
    def auth_configured(self) -> bool:
        return bool(self.token or self.login_configured)

    def describe(self) -> str:
        source = self.openapi_source or "未配置"
        return (
            f"env={self.env}, base_url={self.base_url or '未配置'}, "
            f"openapi={source}, auth={'已配置' if self.auth_configured else '未配置'}, "
            f"allow_write={self.allow_write_operations}, stateful={self.enable_stateful}"
        )


@lru_cache(maxsize=1)
def get_settings() -> ApiSettings:
    env = _env("API_ENV", "TEST_ENV", default="dev")
    config_path = ROOT / "config" / "environments" / f"{env}.yaml"
    if not config_path.exists():
        config_path = ROOT / "config" / "environments" / "dev.yaml"

    raw = {}
    if config_path.exists():
        with config_path.open("r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh) or {}
    api_cfg = raw.get("api", {}) if isinstance(raw, dict) else {}

    base_url = _env("API_BASE_URL", default=str(api_cfg.get("base_url", "")))
    openapi_url = _env("API_OPENAPI_URL", default=str(api_cfg.get("openapi_url", "")))
    openapi_path_value = _env(
        "API_OPENAPI_PATH", default=str(api_cfg.get("openapi_path", ""))
    )
    openapi_path = _resolve_path(openapi_path_value)

    return ApiSettings(
        env=env,
        base_url=base_url.rstrip("/"),
        openapi_url=openapi_url,
        openapi_path=openapi_path,
        timeout=_as_float(
            _env("API_TIMEOUT", default=str(api_cfg.get("timeout", 10))), 10.0
        ),
        verify_tls=_as_bool(
            _env("API_VERIFY_TLS", default=str(api_cfg.get("verify_tls", True))), True
        ),
        health_path=_env(
            "API_HEALTH_PATH", default=str(api_cfg.get("health_path", "health"))
        ).lstrip("/"),
        example_path=_env(
            "API_EXAMPLE_PATH", default=str(api_cfg.get("example_path", ""))
        ).lstrip("/"),
        login_path=_env(
            "API_LOGIN_PATH", default=str(api_cfg.get("login_path", "auth/login"))
        ).lstrip("/"),
        login_method=_env(
            "API_LOGIN_METHOD", default=str(api_cfg.get("login_method", "POST"))
        ).upper(),
        login_username=_env("API_USERNAME", default=""),
        login_password=_env("API_PASSWORD", default=""),
        login_username_field=_env(
            "API_LOGIN_USERNAME_FIELD",
            default=str(api_cfg.get("login_username_field", "username")),
        ),
        login_password_field=_env(
            "API_LOGIN_PASSWORD_FIELD",
            default=str(api_cfg.get("login_password_field", "password")),
        ),
        token=_env("API_TOKEN", default=""),
        token_json_path=_env(
            "API_TOKEN_JSON_PATH",
            default=str(api_cfg.get("token_json_path", "access_token")),
        ),
        contract_max_examples=_as_int(
            _env(
                "API_CONTRACT_MAX_EXAMPLES",
                default=str(api_cfg.get("contract_max_examples", 50)),
            ),
            50,
        ),
        allow_write_operations=_as_bool(
            _env(
                "API_ALLOW_WRITE_OPERATIONS",
                default=str(api_cfg.get("allow_write_operations", False)),
            ),
            False,
        ),
        enable_stateful=_as_bool(
            _env(
                "API_ENABLE_STATEFUL",
                default=str(api_cfg.get("enable_stateful", False)),
            ),
            False,
        ),
    )
