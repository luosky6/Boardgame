"""SES 对外公开的接口。其他模块只能从这里导入（docs/architecture/modules.md）。"""

from app.ses.service.common import BindCheck, register_bind_check, release_if_empty
from app.ses.service.moves import move_seats
from app.ses.service.operations import correct_start, remove_seats, set_note
from app.ses.service.players import (
    bind_by_customer,
    bind_by_staff,
    get_session,
    register_players,
    swap_binding,
    unbind,
)

__all__ = [
    "BindCheck",
    "bind_by_customer",
    "bind_by_staff",
    "correct_start",
    "get_session",
    "move_seats",
    "register_bind_check",
    "register_players",
    "release_if_empty",
    "remove_seats",
    "set_note",
    "swap_binding",
    "unbind",
]
