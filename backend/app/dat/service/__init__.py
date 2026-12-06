"""DAT 对外公开的接口：只有种子和启动用；报表只给本模块路由用。"""

from app.dat.service.definitions import ensure_definitions
from app.dat.service.tracking import ensure_default_settings

__all__ = ["ensure_default_settings", "ensure_definitions"]
