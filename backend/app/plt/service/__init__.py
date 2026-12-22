"""PLT 对外公开的接口。其他模块只能从这里导入（见 docs/architecture/modules.md）。"""

from app.plt.service import audit, config, dicts, events, idempotency, notify, scheduler, stats

__all__ = ["audit", "config", "dicts", "events", "idempotency", "notify", "scheduler", "stats"]
