"""通知端口（订阅消息等，硬性规则 6）。

- mock：只在日志里记录"模板 + 人数"（不含用户 ID 或任何个人资料），同时保存在内存里供测试检查。
- weapp：微信订阅消息的正式实现，由接手方完成。

通知是尽力而为：发送失败只记日志，不影响业务事务。调用方应在事件订阅者里发送，而不是在业务事务里。
"""

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Sent:
    template: str
    user_ids: tuple[uuid.UUID, ...]
    data: dict[str, Any] = field(default_factory=dict)


class Notifier(Protocol):
    def send(self, user_ids: list[uuid.UUID], template: str, data: dict[str, Any]) -> None: ...


class MockNotifier:
    def __init__(self) -> None:
        self.sent: list[Sent] = []

    def send(self, user_ids: list[uuid.UUID], template: str, data: dict[str, Any]) -> None:
        self.sent.append(Sent(template, tuple(user_ids), dict(data)))
        log.info("notify(mock) template=%s recipients=%d", template, len(user_ids))


class WeappNotifier:
    def send(self, user_ids: list[uuid.UUID], template: str, data: dict[str, Any]) -> None:
        raise NotImplementedError("微信订阅消息的正式实现由接手方完成")


_mock = MockNotifier()


def notifier() -> Notifier:
    if get_settings().notify_provider == "weapp":
        return WeappNotifier()
    return _mock


def mock_sent() -> list[Sent]:
    """测试用：模拟实现记录的发送。"""
    return _mock.sent


def send(user_ids: list[uuid.UUID], template: str, data: dict[str, Any] | None = None) -> None:
    ids = list(dict.fromkeys(user_ids))
    if not ids:
        return
    try:
        notifier().send(ids, template, data or {})
    except Exception:  # 通知失败不影响业务
        log.exception("notify failed template=%s recipients=%d", template, len(ids))
