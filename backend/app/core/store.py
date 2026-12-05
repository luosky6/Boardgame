"""门店上下文（PLT-05）。所有核心数据都带 store_id。

S1 没有门店表（STR 模块在 S2 建立），当前门店固定为配置中的默认门店。
门店 ID 由门店编号按固定命名空间生成（UUIDv5），S2 建立门店表时，种子门店使用同一个 ID。
"""

import uuid

from app.core.config import get_settings

STORE_ID_NAMESPACE = uuid.UUID("6f1c2f5e-7a43-4c39-9a8e-3a5b2a1d0c11")


def store_id_for_code(code: str) -> uuid.UUID:
    return uuid.uuid5(STORE_ID_NAMESPACE, code)


def current_store_id() -> uuid.UUID:
    return store_id_for_code(get_settings().default_store_code)
