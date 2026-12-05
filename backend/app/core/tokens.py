"""不可猜测的令牌：数据库里只存哈希（会话、邀请码、桌位标签、身份码）。"""

import hashlib
import secrets


def new_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
