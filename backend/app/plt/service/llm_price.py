"""模型单价（配置 plt.llm_price，S28d）：规则问答和门店助手共用一份，只用来估算和记账。

单位是微元 / 千 token（1 元 = 1,000,000 微元）。改单价不影响已经记账的费用。
"""

from datetime import datetime, time, timedelta
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.plt.service import audit, config

SETTINGS_KEY = "plt.llm_price"
# 预留往后看、结算往前看这么久：比最长的一次调用（建库起草 5 分钟）长，
# 所以进入高峰前预留、进入高峰后结算时，结算不会超过预留（S34）
PEAK_MARGIN = 10  # 分钟

_HM = r"([01]\d|2[0-3]):[0-5]\d"
PeakSpan = Annotated[str, StringConstraints(pattern=rf"^{_HM}-{_HM}$")]


def _span(text: str) -> tuple[time, time]:
    start, end = text.split("-")
    return time.fromisoformat(start), time.fromisoformat(end)


class LlmPrice(BaseModel):
    """默认值按 DeepSeek 2026-12-24 公布的价格：单价填高峰价，非高峰打五折（S34）。"""

    model_config = ConfigDict(extra="forbid")

    price_in: int = Field(default=2000, ge=0, le=1_000_000)
    price_cached: int = Field(default=40, ge=0, le=1_000_000)
    price_out: int = Field(default=8000, ge=0, le=1_000_000)
    # 找规则（S27f）：每次成功的网页搜索或网页读取，单位微元 / 次（5000 = 0.005 元）
    price_web: int = Field(default=5000, ge=0, le=1_000_000)

    # 建规则库（S24c）：识别一页扫描件，单位微元 / 页（1500 = 每千页 1.5 元）
    price_ocr: int = Field(default=1500, ge=0, le=1_000_000)

    # 高峰时段（周一到周五，Asia/Shanghai）；其余时间三种 token 单价按百分比算
    peak_hours: list[PeakSpan] = Field(
        default_factory=lambda: ["09:00-12:00", "14:00-18:00"], max_length=6
    )
    off_peak_percent: int = Field(default=50, ge=0, le=100)

    @field_validator("peak_hours")
    @classmethod
    def _ordered(cls, spans: list[str]) -> list[str]:
        for x in spans:
            start, end = _span(x)
            if start >= end:
                raise ValueError("高峰时段的开始要早于结束")
        return spans

    def peak(self, at: datetime, *, ahead: bool = False) -> bool:
        """现在或刚才是不是高峰；ahead：接下来一会儿会进入高峰也算。

        法定节假日不判断，按高峰算，只会偏高。
        """
        spans = [_span(x) for x in self.peak_hours]
        for minutes in range(-PEAK_MARGIN, PEAK_MARGIN + 1 if ahead else 1):
            local = (at + timedelta(minutes=minutes)).astimezone(clock.DISPLAY_TZ)
            if local.weekday() < 5 and any(a <= local.time() < b for a, b in spans):
                return True
        return False

    def cost_micro(self, tokens_in: int, tokens_cached: int, tokens_out: int) -> int:
        """结算用：按现在的时段算费用（微元），不足 1 微元按 1 算。"""
        return self._micro(tokens_in, tokens_cached, tokens_out, self.peak(clock.now()))

    def hold_micro(self, tokens_in: int, tokens_out: int) -> int:
        """预留用：没命中缓存，并且调用期间可能进入高峰。不会低于这次调用的结算。"""
        return self._micro(tokens_in, 0, tokens_out, self.peak(clock.now(), ahead=True))

    def _micro(self, tokens_in: int, tokens_cached: int, tokens_out: int, peak: bool) -> int:
        total = (
            tokens_in * self.price_in
            + tokens_cached * self.price_cached
            + tokens_out * self.price_out
        )
        return -(-total * (100 if peak else self.off_peak_percent) // 100_000)


def max_tokens_in(*texts: str) -> int:
    """估算输入长度，只会偏高：中文每字 1 个 token，英文每 2 个字符 1 个（实际约 4 个）。"""
    ascii_chars = sum(1 for t in texts for c in t if c.isascii())
    return sum(map(len, texts)) - ascii_chars // 2


async def get_price(session: AsyncSession) -> LlmPrice:
    value = await config.get(session, SETTINGS_KEY)
    # 分时段（S34）之前保存的单价没有这一项：照原样全天一个价，不自动打折
    return LlmPrice.model_validate({"off_peak_percent": 100} | value) if value else LlmPrice()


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
