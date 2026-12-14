"""手写业务模型示例。

从 OpenAPI 生成的模型放到 generated.py（由 scripts/generate_models.py 生成）。
这里放生成器无法表达、或需要更严格业务约束的模型。
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class Order(BaseModel):
    """示例模型：按实际接口字段修改。"""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    order_id: int = Field(alias="orderId")
    symbol: str
    amount: Decimal
    status: str
