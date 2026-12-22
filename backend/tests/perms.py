"""测试用：预设"店员"角色默认有的权限点（permissions.md §3）。

与 iam.permission 是否一致由 tests/iam/test_permission_menu.py 核对。
"""

STAFF_DEFAULT_CODES: frozenset[str] = frozenset(
    {
        "ses.table.lock",
        "ses.seat.add",
        "ses.seat.bind",
        "ses.seat.remove",
        "ses.seat.correct_start",
        "ses.seats.move",
        "ses.checkout.assist",
        "str.table.maintain",
        "gam.placement.manage",
        "gam.reshelve",
        "gam.copy.status",
        "gam.rental",
        "txn.payment.offline",
        "txn.voucher.redeem",
        "mbr.student.verify",
        "mbr.points.redeem",
        "rsv.manage",
        "ops.ticket.handle",
        "ops.checklist.run",
        "ops.exception.handle",
        "ops.register",
        "rul.ask",
        "iam.user.view",
        "iot.view",
    }
)
