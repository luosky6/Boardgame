"""OPS 对外接口（其他模块只能通过这里调用，硬性规则 1）。"""

from app.ops.schemas import ChecklistItemIn, ChecklistTemplateIn, OpsSettings
from app.ops.service.checklists import create_template, list_templates
from app.ops.service.settings import ensure_default_settings, get_settings
from app.ops.service.stats import (
    LiveCounts,
    live_counts,
    reshelve_minutes,
)

__all__ = [
    "LiveCounts",
    "live_counts",
    "reshelve_minutes",
    "ChecklistItemIn",
    "ChecklistTemplateIn",
    "OpsSettings",
    "create_template",
    "ensure_default_settings",
    "get_settings",
    "list_templates",
]
