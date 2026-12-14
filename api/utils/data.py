"""测试数据辅助函数。"""

from __future__ import annotations

import uuid


def unique_suffix() -> str:
    """短唯一后缀，用于用户名、订单号等测试数据。"""
    return uuid.uuid4().hex[:12]


def unique_email(prefix: str = "api_test") -> str:
    return f"{prefix}_{unique_suffix()}@example.com"
