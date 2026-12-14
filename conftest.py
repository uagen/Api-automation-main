"""pytest 全局配置与 fixture 注册。"""

from __future__ import annotations

import os

import pytest

pytest_plugins = [
    "api.fixtures.settings",
    "api.fixtures.auth",
    "api.fixtures.client",
]


def pytest_configure(config):
    config.addinivalue_line("markers", "api: API 测试")
    config.addinivalue_line("markers", "contract: OpenAPI 契约测试")
    config.addinivalue_line("markers", "smoke: 冒烟测试")
    config.addinivalue_line("markers", "example: 业务用例模板")
    config.addinivalue_line("markers", "stateful: 状态流转测试")
    config.addinivalue_line("markers", "destructive: 会修改测试环境数据的用例")
    config.addinivalue_line("markers", "generated: AI 生成的测试草稿")
    config.addinivalue_line("markers", "needs_review: 需要人工确认预期的生成用例")
    config.addinivalue_line("markers", "requirement(id): 关联需求编号")


def pytest_collection_modifyitems(config, items):
    """AI 生成的草稿默认跳过，评审后通过 RUN_GENERATED_TESTS=true 显式运行。"""
    if os.getenv("RUN_GENERATED_TESTS", "").strip().lower() in {"1", "true", "yes", "on"}:
        return
    skip_generated = pytest.mark.skip(
        reason="AI 生成用例默认跳过；评审后设置 RUN_GENERATED_TESTS=true 运行"
    )
    for item in items:
        if item.get_closest_marker("generated"):
            item.add_marker(skip_generated)


def pytest_sessionstart(session):
    from api.settings import get_settings

    try:
        print(f"\n[api] {get_settings().describe()}")
    except Exception as exc:  # 配置异常不应阻断收集，具体测试会给出更明确的错误
        print(f"\n[api] 配置加载失败: {type(exc).__name__}: {exc}")
