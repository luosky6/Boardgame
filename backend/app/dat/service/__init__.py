"""DAT 对外公开的接口：种子和启动用；S27c 起另给门店助手只读的报表函数。

报表函数与后台报表接口同一口径（权限由调用方检查：门店助手按 dat.report.view）。
用 report_ 前缀命名，避免和同名子模块冲突。
"""

from app.dat.service.channels import report as report_channels
from app.dat.service.definitions import ensure_definitions
from app.dat.service.forecast import forecast as report_forecast
from app.dat.service.ops_report import ops_report as report_ops
from app.dat.service.overview import overview as report_overview
from app.dat.service.payback import advice as report_purchase_advice
from app.dat.service.payback import payback as report_payback
from app.dat.service.tracking import ensure_default_settings

__all__ = [
    "ensure_default_settings",
    "ensure_definitions",
    "report_channels",
    "report_forecast",
    "report_ops",
    "report_overview",
    "report_payback",
    "report_purchase_advice",
]
