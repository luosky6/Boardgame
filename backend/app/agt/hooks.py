"""AGT 的启动注册和订阅的事件。

- 把费用账本注册给 RUL（RUL 不依赖 AGT，ADR 0014）。
- 用户注销 → 删除本人的门店助手对话（store-assistant §8）。
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.service import upkeep
from app.agt.service.ledger import RulLedger
from app.plt.service.events import Event, subscribe
from app.rul.service import set_ledger

set_ledger(RulLedger())


@subscribe("agt.privacy", "USER_DELETED")
async def on_user_deleted(session: AsyncSession, event: Event) -> None:
    await upkeep.delete_user(session, uuid.UUID(event.payload["user_id"]))
