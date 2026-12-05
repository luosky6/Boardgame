"""IAM 的纯规则：用户编号、手机号加密与脱敏。不依赖数据库和 FastAPI。"""

import base64
import hashlib
import os
import re

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PHONE_RE = re.compile(r"^1\d{10}$")


def user_code(n: int) -> str:
    return f"U{n:06d}"


def mask_phone(phone: str) -> str:
    return f"{phone[:3]}****{phone[-4:]}"


def _key(secret: str) -> bytes:
    return hashlib.sha256(f"iam.phone:{secret}".encode()).digest()


def encrypt_phone(phone: str, secret: str) -> str:
    nonce = os.urandom(12)
    data = AESGCM(_key(secret)).encrypt(nonce, phone.encode(), b"phone")
    return base64.urlsafe_b64encode(nonce + data).decode()


def decrypt_phone(token: str, secret: str) -> str:
    raw = base64.urlsafe_b64decode(token)
    return AESGCM(_key(secret)).decrypt(raw[:12], raw[12:], b"phone").decode()
