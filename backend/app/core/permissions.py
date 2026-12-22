"""权限点编码清单（docs/domain/permissions.md §3，ADR 0015）。

这里只放编码：接口守卫 `require_permission("<编码>")` 只认这份清单，改动要经过代码审查和测试。
名称、分组、店员默认、是否需原因在表 `iam.permission`；新增编码要同时写迁移，启动时核对两边一致。
"""

ALL_CODES: frozenset[str] = frozenset(
    {
        # SES 营业会话
        "ses.table.lock",
        "ses.seat.add",
        "ses.seat.bind",
        "ses.seat.remove",
        "ses.seat.correct_start",
        "ses.seats.move",
        "ses.checkout.assist",
        "ses.checkout.debt",
        "ses.checkout.write_off",
        # STR 门店
        "str.table.maintain",
        "str.layout.manage",
        # GAM 桌游资产
        "gam.placement.manage",
        "gam.reshelve",
        "gam.copy.status",
        "gam.rental",
        "gam.catalog.manage",
        # TXN 交易
        "txn.payment.offline",
        "txn.refund",
        "txn.discount",
        "txn.waive",
        "txn.pricing.manage",
        "txn.voucher.redeem",
        "txn.finance.view",
        "txn.reconcile",
        # MBR 会员
        "mbr.student.verify",
        "mbr.product.manage",
        "mbr.wallet.adjust",
        "mbr.segment.view",
        "mbr.segment.manage",
        "mbr.points.manage",
        "mbr.points.adjust",
        "mbr.points.redeem",
        # RSV 预约
        "rsv.manage",
        # OPS 运营
        "ops.ticket.handle",
        "ops.ticket.assign",
        "ops.checklist.run",
        "ops.checklist.template",
        "ops.exception.handle",
        "ops.register",
        # RUL 规则助手（S24a）
        "rul.ask",
        "rul.manage",
        "agt.workbench",
        # IAM / PLT / DAT
        "iam.user.view",
        "iam.staff.manage",
        "plt.config.manage",
        "plt.audit.view",
        "dat.report.view",
        "dat.export",
        "dat.channel.manage",
        "dat.external.manage",
        # IOT（IoT 轨道 I0）
        "iot.view",
        "iot.manage",
    }
)
