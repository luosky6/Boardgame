"""主键：应用生成 UUIDv7（按时间有序），见 docs/architecture/erd.md §0。"""

import uuid


def new_id() -> uuid.UUID:
    return uuid.uuid7()
