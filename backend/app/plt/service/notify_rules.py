"""群机器人发送规则（配置 plt.notify，S28d）：哪些工单、异常同时发到群里。

只影响是否发到群，店员端的站内通知不变。取值来自数据字典 ops.ticket_type、ops.exception_type。
"""

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError
from app.core.store import current_store_id
from app.plt.service import audit, config, dicts

SETTINGS_KEY = "plt.notify"
TICKET_DICT = "ops.ticket_type"
EXCEPTION_DICT = "ops.exception_type"
SILENT_TICKET = "RESHELVE"  # 归位工单只刷新列表，不提醒，不能选


class NotifyRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 默认是需要人马上过去的几类
    ticket_types: list[str] = Field(
        default_factory=lambda: ["CALL", "CHECKOUT_HELP", "TEACH", "RULES"], max_length=50
    )
    # 空值（null）= 全部，包括以后新增的异常类型
    exception_types: list[str] | None = Field(default=None, max_length=50)

    def ticket_to_bot(self, kind: str) -> bool:
        return kind in self.ticket_types

    def exception_to_bot(self, kind: str) -> bool:
        return self.exception_types is None or kind in self.exception_types


async def get_rules(session: AsyncSession) -> NotifyRules:
    value = await config.get(session, SETTINGS_KEY)
    return NotifyRules.model_validate(value) if value else NotifyRules()


async def _check(session: AsyncSession, type_code: str, values: list[str]) -> None:
    known = await dicts.labels(session, type_code)
    bad = [v for v in values if v not in known or v == SILENT_TICKET]
    if bad:
        raise AppError(
            "PLT_NOTIFY_TYPE", f"这些类型不能选：{'、'.join(bad)}", details={"values": bad}
        )


async def put_rules(session: AsyncSession, data: NotifyRules, *, actor: Principal) -> NotifyRules:
    data.ticket_types = list(dict.fromkeys(data.ticket_types))
    await _check(session, TICKET_DICT, data.ticket_types)
    if data.exception_types is not None:
        data.exception_types = list(dict.fromkeys(data.exception_types))
        await _check(session, EXCEPTION_DICT, data.exception_types)
    before = await get_rules(session)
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
        action="plt.notify.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data
