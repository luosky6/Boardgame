"""容器启动的第一步：配置不合格就退出，不去迁移数据库（S46）。用法：python -m app.startup_check"""

import sys

from app.core.config import get_settings


def main() -> int:
    try:
        get_settings().check_production_safety()
    except (RuntimeError, ValueError) as e:
        print(f"配置检查没有通过：{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
