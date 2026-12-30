"""结构化 JSON 日志：每条日志带请求 ID，个人资料自动脱敏（CLAUDE.md 硬性规则 9）。

脱敏分两层：
1. 按字段名：extra 中出现 phone、openid、nickname 等字段时，值被替换。
2. 按内容：消息文本中出现手机号、openid 形态的字符串时被遮盖；
   报错里数据库给出的行内容（DETAIL）和校验失败的原值也被遮盖（S48）。
"""

import json
import logging
import re
import sys
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

SENSITIVE_KEYS = frozenset(
    {
        "phone",
        "phone_number",
        "mobile",
        "openid",
        "unionid",
        "nickname",
        "avatar_url",
        "id_card",
        "password",
        "token",
        "secret",
        "authorization",
        "session_key",
        "pay_code",
        "tag_token",
    }
)
MASK = "***"

# 中国大陆手机号（前后不是数字）
_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
# 微信 openid / unionid 的常见形态：o 开头、28 位左右的字母数字和 -_
_OPENID_RE = re.compile(r"(?<![A-Za-z0-9_-])o[A-Za-z0-9_-]{26,30}(?![A-Za-z0-9_-])")

# 数据库报错的 DETAIL 带着整行数据或冲突的值，可能有多行，到下一段为止
_DB_DETAIL_RE = re.compile(
    r"(DETAIL:).*?"
    r"(?=\n\s*(?:HINT:|CONTEXT:|\[SQL:|\(Background|Traceback|The above|During handling)|\Z)",
    re.DOTALL,
)
# pydantic 校验报错带着原值
_INPUT_RE = re.compile(r"(input_value=).*?(?=, input_type=)", re.DOTALL)
_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")

_STANDARD_ATTRS = frozenset(
    vars(logging.LogRecord("", 0, "", 0, "", None, None)).keys() | {"message", "asctime"}
)


def get_request_id() -> str | None:
    return _request_id.get()


def set_request_id(value: str | None) -> Any:
    return _request_id.set(value)


def reset_request_id(token: Any) -> None:
    _request_id.reset(token)


def new_request_id() -> str:
    return uuid.uuid4().hex


def accept_request_id(value: str | None) -> str:
    """调用方给的请求编号只收普通字符，免得把别的内容带进日志；不符合就新生成。"""
    return value if value and _REQUEST_ID_RE.fullmatch(value) else new_request_id()


def mask_text(text: str) -> str:
    text = _DB_DETAIL_RE.sub(rf"\1 {MASK}", text)
    text = _INPUT_RE.sub(rf"\1{MASK}", text)
    text = _PHONE_RE.sub(lambda m: f"{m.group(1)}****{m.group(2)}", text)
    return _OPENID_RE.sub(MASK, text)


def redact(value: Any, key: str | None = None) -> Any:
    if key is not None and key.lower() in SENSITIVE_KEYS:
        return MASK
    if isinstance(value, dict):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return mask_text(value)
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": mask_text(record.getMessage()),
            "request_id": get_request_id(),
        }
        extra = {k: v for k, v in vars(record).items() if k not in _STANDARD_ATTRS}
        if extra:
            payload["extra"] = redact(extra)
        if record.exc_info:
            payload["exc"] = mask_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers[:] = []
        logging.getLogger(name).propagate = True
    # 访问日志由 app.access 中间件输出（带请求 ID、不含 IP）。
    # uvicorn 自带的访问日志含客户端 IP，关闭
    logging.getLogger("uvicorn.access").disabled = True
    # 请求库默认逐条记下完整网址，查询参数里有搜索词或密钥（S48）
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
