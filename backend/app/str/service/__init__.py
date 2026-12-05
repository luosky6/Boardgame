"""STR 对外公开的接口。其他模块只能从这里导入（docs/architecture/modules.md）。"""

from app.str.service.store import (
    business_day,
    business_hours_on,
    ensure_store,
    get_store,
    update_store,
)
from app.str.service.tables import (
    MaintenanceCheck,
    create_shelf,
    create_table,
    create_table_type,
    get_table,
    issue_tag,
    list_shelves,
    list_table_types,
    list_tables,
    register_maintenance_check,
    resolve_tag,
    set_table_service,
    update_shelf,
    update_table,
    update_table_type,
)

__all__ = [
    "MaintenanceCheck",
    "business_day",
    "business_hours_on",
    "create_shelf",
    "create_table",
    "create_table_type",
    "ensure_store",
    "get_store",
    "get_table",
    "issue_tag",
    "list_shelves",
    "list_table_types",
    "list_tables",
    "register_maintenance_check",
    "resolve_tag",
    "set_table_service",
    "update_shelf",
    "update_store",
    "update_table",
    "update_table_type",
]
