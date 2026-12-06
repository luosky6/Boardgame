"""企业微信群机器人适配器（店员通知，ADR 0008，硬性规则 6）。

- mock：只在日志里记"模板 + 条数"，同时留在内存里供测试检查。
- wecom：POST 到群机器人 webhook（地址只放环境变量 GROUP_BOT_WEBHOOK），正式实现由接手方完成。

消息只含桌号、类型和链接，不含个人资料。
"""

import logging
from dataclasses import dataclass
from typing import Protocol

from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class BotMessage:
    template: str
    text: str


class GroupBot(Protocol):
    async def send(self, msg: BotMessage) -> None: ...


class MockGroupBot:
    def __init__(self) -> None:
        self.sent: list[BotMessage] = []

    async def send(self, msg: BotMessage) -> None:
        self.sent.append(msg)
        log.info("group_bot(mock) template=%s count=1", msg.template)


class WecomGroupBot:
    async def send(self, msg: BotMessage) -> None:
        if not get_settings().group_bot_webhook:
            raise RuntimeError("没有配置 GROUP_BOT_WEBHOOK")
        raise NotImplementedError("企业微信群机器人的正式实现由接手方完成（ADR 0008）")


_mock = MockGroupBot()


def group_bot() -> GroupBot:
    if get_settings().group_bot_provider == "wecom":
        return WecomGroupBot()
    return _mock


def mock_sent() -> list[BotMessage]:
    return _mock.sent
