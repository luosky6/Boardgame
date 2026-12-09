"""TXN 对外接口（其他模块只能通过这里调用，硬性规则 1）。"""

from app.txn.schemas import (
    CartItem,
    ChargeOut,
    DailyReport,
    DailyReportOut,
    HourRevenue,
    OrderBrief,
    OrderOut,
    ProductOrderOut,
    SeatQuoteItem,
    SeatSegment,
)
from app.txn.service.charges import (
    SeatRef,
    has_pending_charges,
    place_product_order,
    seat_charges,
)
from app.txn.service.deposits import (
    DepositState,
    FeeOrder,
    create_deposit_order,
    create_rental_deposit_order,
    create_rental_fee_order,
    deposit_state,
    deposit_states,
    forfeit_deposit,
    refund_deposit,
    void_unpaid_deposit,
)
from app.txn.service.orders import (
    create_debt_orders,
    create_write_off_orders,
    get_order,
    has_outstanding_debt,
    list_debts,
    quote,
    void_order,
)
from app.txn.service.pricing import (
    create_version,
    holidays_between,
    list_versions,
    publish_version,
)
from app.txn.service.promotions import coupon_template_exists, coupon_template_names
from app.txn.service.promotions import issue_system as issue_coupon_system
from app.txn.service.reports import MAX_DAYS as REPORT_MAX_DAYS
from app.txn.service.reports import daily as daily_report
from app.txn.service.reports import hourly as hourly_revenue
from app.txn.service.stats import (
    OrderStat,
    PointsBasis,
    points_basis,
    product_names,
    rental_fee_income,
    seat_time_fees,
    spend_by_user,
    stat_orders,
)

__all__ = [
    "PointsBasis",
    "points_basis",
    "product_names",
    "rental_fee_income",
    "seat_time_fees",
    "OrderStat",
    "spend_by_user",
    "issue_coupon_system",
    "coupon_template_exists",
    "coupon_template_names",
    "stat_orders",
    "DailyReport",
    "DailyReportOut",
    "REPORT_MAX_DAYS",
    "daily_report",
    "hourly_revenue",
    "HourRevenue",
    "holidays_between",
    "DepositState",
    "FeeOrder",
    "create_deposit_order",
    "create_rental_deposit_order",
    "create_rental_fee_order",
    "deposit_state",
    "deposit_states",
    "forfeit_deposit",
    "refund_deposit",
    "void_unpaid_deposit",
    "CartItem",
    "ChargeOut",
    "ProductOrderOut",
    "SeatRef",
    "has_pending_charges",
    "place_product_order",
    "seat_charges",
    "OrderBrief",
    "OrderOut",
    "SeatQuoteItem",
    "SeatSegment",
    "create_debt_orders",
    "create_version",
    "list_versions",
    "publish_version",
    "create_write_off_orders",
    "get_order",
    "has_outstanding_debt",
    "list_debts",
    "quote",
    "void_order",
]
