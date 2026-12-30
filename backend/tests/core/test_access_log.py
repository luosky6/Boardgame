"""S48：日志里没有支付码、桌位令牌、写入数据库的值，仍有路由、状态和请求编号。"""

import json
import logging
import re
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.db import get_engine
from app.core.logging import JsonFormatter, configure_logging
from app.main import create_app
from tests.plt.helpers import client

MARK = "S48MARKER0123456789"
NGINX = Path(__file__).resolve().parents[3] / "infra/nginx/http-common.conf"

# 路径里不是编号（*_id、id、sid 等 UUID）的参数：是凭证的 Nginx 要遮住，其余是普通编码
SECRET = {"token", "pay_code", "user_code"}
SECRET_PATHS = {"/api/v1/iam/users/{code}", "/api/v1/mbr/points/redemptions/by-code/{code}"}
PLAIN = {"kind", "period", "day", "type_code", "value", "key", "code"}


@pytest.fixture
def access():
    """收集访问日志。create_app 会换掉根日志的处理器，所以直接挂在 app.access 上。"""
    lines: list[dict] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(json.loads(JsonFormatter().format(record)))

    logger, handler = logging.getLogger("app.access"), Collect()
    logger.addHandler(handler)
    logger.disabled = False  # 迁移工具会停用已有的日志
    yield lines
    logger.removeHandler(handler)


@pytest.mark.parametrize(
    ("url", "route"),
    [
        (f"/api/v1/txn/pay/{MARK}?x={MARK}", "/api/v1/txn/pay/{pay_code}"),
        (f"/api/v1/ses/tables/{MARK}", "/api/v1/ses/tables/{token}"),
        (f"/api/v1/no-such/{MARK}", "-"),
    ],
)
async def test_access_log_has_route_not_code(access, url, route):
    async with client() as c:
        r = await c.get(url, headers={"X-Request-ID": "s48-req"})
    [line] = access
    assert line["extra"]["route"] == route
    assert line["extra"]["status"] == r.status_code
    assert MARK not in json.dumps(line)
    assert r.headers["X-Request-ID"] == "s48-req"


async def test_access_log_status_500_when_handler_crashes(access):
    app = create_app()

    @app.get("/boom/{token}")
    async def boom(token: str) -> None:
        raise RuntimeError("x")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        await c.get(f"/boom/{MARK}")
    [line] = access
    assert (line["extra"]["route"], line["extra"]["status"]) == ("/boom/{token}", 500)


@pytest.mark.parametrize("bad", ["a b", "x" * 65, "13812345678<script>"])
async def test_bad_request_id_is_replaced(bad):
    async with client() as c:
        r = await c.get("/health", headers={"X-Request-ID": bad})
    assert re.fullmatch(r"[0-9a-f]{32}", r.headers["X-Request-ID"])


def _format_exc(exc: BaseException) -> str:
    record = logging.LogRecord(
        "t", logging.ERROR, __file__, 1, "出错", None, (type(exc), exc, exc.__traceback__)
    )
    return JsonFormatter().format(record)


async def test_database_error_has_no_values():
    with pytest.raises(IntegrityError) as e:
        async with get_engine().begin() as conn:
            await conn.execute(text("CREATE TEMP TABLE s48 (v text CONSTRAINT uq_s48 UNIQUE)"))
            for _ in range(2):
                await conn.execute(text("INSERT INTO s48 VALUES (:v)"), {"v": f"{MARK}\n{MARK}"})
    out = _format_exc(e.value)
    assert MARK not in out
    assert "uq_s48" in out and "INSERT INTO s48" in out


def test_validation_error_has_no_input():
    class M(BaseModel):
        n: int

    with pytest.raises(ValidationError) as e:
        M.model_validate({"n": MARK})
    out = _format_exc(e.value)
    assert MARK not in out and "int_parsing" in out


def test_http_client_does_not_log_urls():
    configure_logging("INFO")
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)


def _nginx_rules() -> list[tuple[re.Pattern[str], str]]:
    block = re.search(r"map \$uri \$safe_uri \{(.*?)\n\}", NGINX.read_text(), re.S)
    assert block, "http-common.conf 里没有遮盖规则"
    found = re.findall(r'^\s*"~\*(.+?)"\s+"?([^";]+)"?;', block[1], re.M)
    # Python 的 re 用 (?P<名字>)，其余写法和 PCRE 一致
    return [(re.compile(p.replace("(?<", "(?P<"), re.I), out) for p, out in found]


def test_nginx_masks_every_secret_in_paths():
    rules = _nginx_rules()
    seen = 0
    for route in create_app().openapi()["paths"]:
        for name in re.findall(r"\{(\w+)\}", route):
            if name.endswith("id"):
                continue
            secret = name in SECRET or route in SECRET_PATHS
            assert secret or name in PLAIN, f"{route} 的 {name} 是不是凭证？写进本文件的名单"
            if not secret:
                continue
            seen += 1
            url = route.replace(f"{{{name}}}", MARK)
            hit = next((out for p, out in rules if p.search(url)), None)
            assert hit is not None, f"Nginx 没有遮住 {route}"
    assert seen >= 10
