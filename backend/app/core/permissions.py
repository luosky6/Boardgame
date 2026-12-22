"""权限点清单（docs/domain/permissions.md §3）。

权限点在代码中定义，角色是一组权限点。这里只放常量，不依赖任何模块：
IAM 用它初始化预设角色，各模块的路由用它声明所需权限。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Permission:
    code: str
    label: str
    group: str
    staff_default: bool  # 预设"店员"角色是否默认拥有
    requires_reason: bool = False


_P = Permission

PERMISSIONS: tuple[Permission, ...] = (
    # SES 营业会话
    _P("ses.table.lock", "锁桌（给空闲桌第一次入桌登记）", "营业会话", True),
    _P("ses.seat.add", "入桌登记", "营业会话", True),
    _P("ses.seat.bind", "绑定玩家身份；解除、调换绑定", "营业会话", True),
    _P("ses.seat.remove", "移除登记错的玩家", "营业会话", True, requires_reason=True),
    _P("ses.seat.correct_start", "修正玩家开始时间", "营业会话", True, requires_reason=True),
    _P("ses.seats.move", "换桌、合桌、拆桌", "营业会话", True),
    _P("ses.checkout.assist", "店员结账", "营业会话", True),
    _P("ses.checkout.debt", "代结账转欠款", "营业会话", False, requires_reason=True),
    _P("ses.checkout.write_off", "登记坏账", "营业会话", False, requires_reason=True),
    # STR 门店
    _P("str.table.maintain", "停用 / 恢复桌位", "门店", True, requires_reason=True),
    _P("str.layout.manage", "门店、桌位、货架、地图、桌位标签", "门店", False),
    # GAM 桌游资产
    _P("gam.placement.manage", "登记在桌、改桌、修正", "桌游", True),
    _P("gam.reshelve", "归位", "桌游", True),
    _P("gam.copy.status", "送检、送修、上架", "桌游", True),
    _P("gam.rental", "租借：租出、取消、延期、归还验收", "桌游", True),
    _P("gam.catalog.manage", "作品、版本、库存、标签、兼容关系、退役", "桌游", False),
    # TXN 交易
    _P("txn.payment.offline", "登记线下收款、美团券", "交易", True),
    _P("txn.refund", "退款", "交易", False, requires_reason=True),
    _P("txn.discount", "打折抹零", "交易", False, requires_reason=True),
    _P("txn.waive", "免单", "交易", False, requires_reason=True),
    _P("txn.pricing.manage", "价格版本、促销、优惠券、商品、团购券类型", "交易", False),
    _P("txn.voucher.redeem", "核销团购券", "交易", True),
    _P("txn.finance.view", "订单、支付、对账", "交易", False),
    _P("txn.reconcile", "新建对账、处理对账差异", "交易", False),
    # MBR 会员
    _P("mbr.student.verify", "学生资格核验", "会员", True),
    _P("mbr.product.manage", "会员产品、权益版本", "会员", False),
    _P("mbr.wallet.adjust", "储值调整（冲正）", "会员", False, requires_reason=True),
    _P("mbr.segment.view", "顾客分群名单、自动化规则与执行记录", "会员", False),
    _P("mbr.segment.manage", "分群设置、手动刷新、自动化规则", "会员", False),
    _P("mbr.points.manage", "积分与徽章规则、兑换项、徽章定义（S18）", "会员", False),
    _P("mbr.points.adjust", "手工调整积分（S18）", "会员", False, requires_reason=True),
    _P("mbr.points.redeem", "核销积分兑换单（S18）", "会员", True),
    # RSV 预约
    _P("rsv.manage", "预约、拼团管理", "预约", True),
    # OPS 运营
    _P("ops.ticket.handle", "领取、处理工单", "运营", True),
    _P("ops.ticket.assign", "指派工单", "运营", False),
    _P("ops.checklist.run", "执行待办、交接班", "运营", True),
    _P("ops.checklist.template", "待办和工单模板", "运营", False),
    _P("ops.exception.handle", "处理、关闭异常", "运营", True),
    _P("ops.register", "未满足需求、流失原因等登记", "运营", True),
    # RUL 规则助手（S24a）
    _P("rul.ask", "使用规则助手（不要求在桌）", "规则助手", True),
    _P("rul.manage", "规则助手设置：开关、次数、费用上限", "规则助手", False),
    _P("agt.workbench", "打开门店助手工作台（电脑后台）", "规则助手", False),
    # IAM / PLT / DAT
    _P("iam.user.view", "查看顾客资料（不含手机号原文）", "系统", True),
    _P("iam.staff.manage", "员工、角色、权限", "系统", False),
    _P("plt.config.manage", "规则配置中心", "系统", False),
    _P("plt.audit.view", "审计日志", "系统", False),
    _P("dat.report.view", "店铺状况、运营分析", "系统", False),
    _P("dat.export", "数据导出", "系统", False),
    _P("dat.channel.manage", "获客渠道与营销活动", "系统", False),
    _P("dat.external.manage", "外部数据：天气、校历", "系统", False),
    # IOT（IoT 轨道 I0）
    _P("iot.view", "设备状态、标签推断、处理 RFID 登记建议", "设备", True),
    _P("iot.manage", "设备、区域、天线端口档案与密钥", "设备", False),
)

BY_CODE: dict[str, Permission] = {p.code: p for p in PERMISSIONS}
ALL_CODES: frozenset[str] = frozenset(BY_CODE)
STAFF_DEFAULT_CODES: frozenset[str] = frozenset(p.code for p in PERMISSIONS if p.staff_default)
