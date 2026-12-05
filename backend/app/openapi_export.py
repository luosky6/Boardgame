"""导出 OpenAPI 契约，供前端生成类型（CLAUDE.md 硬性规则 8）。

用法：python -m app.openapi_export <输出路径>
"""

import json
import sys
from pathlib import Path

from app.core.config import AppEnv, Settings
from app.main import create_app


def export(path: Path) -> None:
    spec = create_app(Settings(app_env=AppEnv.DEV, scheduler_enabled=False)).openapi()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("用法：python -m app.openapi_export <输出路径>", file=sys.stderr)
        sys.exit(2)
    export(Path(sys.argv[1]))
