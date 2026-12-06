"""OPS 对外接口（其他模块只能通过这里调用，硬性规则 1）。"""

from app.ops.schemas import OpsSettings
from app.ops.service.settings import ensure_default_settings, get_settings

__all__ = ["OpsSettings", "ensure_default_settings", "get_settings"]
