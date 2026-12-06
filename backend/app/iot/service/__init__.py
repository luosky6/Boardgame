"""IOT 对外公开的接口（其他模块目前不调用；种子数据用设置默认值）。"""

from app.iot.service.devices import ensure_default_settings

__all__ = ["ensure_default_settings"]
