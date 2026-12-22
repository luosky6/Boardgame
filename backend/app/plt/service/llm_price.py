"""模型单价（配置 plt.llm_price，S28d）：规则问答和门店助手共用一份，只用来估算和记账。

单位是微元 / 千 token（1 元 = 1,000,000 微元）。改单价不影响已经记账的费用。
"""

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.plt.service import audit, config

SETTINGS_KEY = "plt.llm_price"


class LlmPrice(BaseModel):
    """默认值按 DeepSeek 2026-12-21 公布的高峰价（空闲时段是一半），所以估算只会偏高。"""

    model_config = ConfigDict(extra="forbid")

    price_in: int = Field(default=2000, ge=0, le=1_000_000)
    price_cached: int = Field(default=40, ge=0, le=1_000_000)
    price_out: int = Field(default=8000, ge=0, le=1_000_000)
    # 找规则（S27f）：每次成功的网页搜索或网页读取，单位微元 / 次（5000 = 0.005 元）
    price_web: int = Field(default=5000, ge=0, le=1_000_000)

    # 建规则库（S24c）：识别一页扫描件，单位微元 / 页（1500 = 每千页 1.5 元）
    price_ocr: int = Field(default=1500, ge=0, le=1_000_000)

    def cost_micro(self, tokens_in: int, tokens_cached: int, tokens_out: int) -> int:
        """费用（微元），不足 1 微元按 1 算。"""
        total = (
            tokens_in * self.price_in
            + tokens_cached * self.price_cached
            + tokens_out * self.price_out
        )
        return -(-total // 1000)


def max_tokens_in(*texts: str) -> int:
    """估算输入长度，只会偏高：中文每字 1 个 token，英文每 2 个字符 1 个（实际约 4 个）。"""
    ascii_chars = sum(1 for t in texts for c in t if c.isascii())
    return sum(map(len, texts)) - ascii_chars // 2


async def get_price(session: AsyncSession) -> LlmPrice:
    value = await config.get(session, SETTINGS_KEY)
    return LlmPrice.model_validate(value) if value else LlmPrice()


async def put_price(session: AsyncSession, data: LlmPrice, *, actor: Principal) -> LlmPrice:
    before = await get_price(session)
    await config.publish(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=clock.now(),
        store_id=current_store_id(),
    )
    await audit.record(
        session,
        actor=actor,
        action="plt.llm_price.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data
