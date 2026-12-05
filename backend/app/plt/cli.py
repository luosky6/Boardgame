"""PLT 运维命令。用法：python -m app.plt.cli replay <event_id>"""

import asyncio
import sys
import uuid

from app.plt.dispatcher import replay


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] != "replay":
        print("用法：python -m app.plt.cli replay <event_id>", file=sys.stderr)
        return 2
    ok = asyncio.run(replay(uuid.UUID(argv[2])))
    print("已重新放回队列" if ok else "没有找到状态为 FAILED 的该事件")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
