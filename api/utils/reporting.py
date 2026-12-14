"""Allure 报告辅助函数。"""

from __future__ import annotations

import json

import allure


def attach_response(response, name: str = "response") -> None:
    """把响应状态、headers 和 body 挂到 Allure。

    不记录请求头，避免 Authorization / Cookie 泄漏。
    """
    allure.attach(
        str(response.status_code),
        name=f"{name} status",
        attachment_type=allure.attachment_type.TEXT,
    )
    allure.attach(
        json.dumps(dict(response.headers), ensure_ascii=False, indent=2),
        name=f"{name} headers",
        attachment_type=allure.attachment_type.JSON,
    )
    allure.attach(
        response.text,
        name=f"{name} body",
        attachment_type=allure.attachment_type.TEXT,
    )
