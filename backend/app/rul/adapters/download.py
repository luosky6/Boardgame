"""规则书下载（S27f，硬性规则 6）：只从公网取 PDF，网址来自网页，一律当作不可信。

- 只允许 http/https 的 80、443 端口，网址里不能带用户名密码。
- 域名自己解析，**所有**地址都是公网地址才放行，然后直接连核对过的那个地址
  （不再解析第二次，防止解析结果中途变成内网地址）；每次跳转都重新核对。
- 不走环境变量里的代理，不带 Cookie；限制大小和总时长，开头必须是 PDF 文件头。
"""

import asyncio
import hashlib
import ipaddress
import socket
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.config import get_settings

MAX_BYTES = 50 * 1024 * 1024  # 占位
MAX_REDIRECTS = 5
TOTAL_SECONDS = 180  # 实测 11 MB 用了 32 秒；改大时 Nginx 的 /rul/sources 读超时也要跟着改
PROBE_SECONDS = 10
MOCK_PDF = b"%PDF-1.4\n% mock rulebook\n%%EOF\n"

Resolve = Callable[[str, int], Awaitable[list[str]]]


class DownloadError(Exception):
    """reason：BLOCKED 地址不允许 / UNREACHABLE 连不上 / GONE 链接已失效 /
    TOO_BIG 太大 / NOT_PDF 不是 PDF。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Saved:
    size: int
    sha256: str


async def _resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(i[4][0]) for i in infos]


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        # 这些写法里藏着一个 IPv4 地址，按里面的地址判断不如直接不用
        if ip.ipv4_mapped or ip.sixtofour or ip.teredo:
            return False
        if ip in ipaddress.ip_network("64:ff9b::/96"):
            return False
    if ip.is_global and not ip.is_multicast:
        return True
    nets = [n.strip() for n in get_settings().rules_download_allow_nets.split(",") if n.strip()]
    return any(ip in ipaddress.ip_network(n) for n in nets)


async def _target(url: str, resolve: Resolve) -> tuple[httpx.URL, str]:
    """核对网址，返回（改成直连地址的网址，原主机名）。"""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError as e:
        raise DownloadError("BLOCKED") from e
    default = {"http": 80, "https": 443}.get(parts.scheme)
    if default is None or not host or parts.username is not None or (port or default) != default:
        raise DownloadError("BLOCKED")
    try:
        host = host.encode("idna").decode() if not host.isascii() else host
        addresses = await resolve(host, default)
    except (OSError, UnicodeError) as e:
        raise DownloadError("UNREACHABLE") from e
    if not addresses:
        raise DownloadError("UNREACHABLE")
    if not all(_public(a) for a in addresses):
        raise DownloadError("BLOCKED")
    # 优先 IPv4：很多服务器没有 IPv6 出口
    pick = next((a for a in addresses if ":" not in a), addresses[0])
    return httpx.URL(url).copy_with(host=pick, fragment=None), host


@asynccontextmanager
async def _open(
    url: str, resolve: Resolve, transport: httpx.AsyncBaseTransport | None
) -> AsyncIterator[httpx.Response]:
    """逐次核对地址并跟随跳转，给出最后那个 200 响应（正文还没有读）。"""
    async with httpx.AsyncClient(
        transport=transport, timeout=15, trust_env=False, follow_redirects=False
    ) as http:
        for _ in range(MAX_REDIRECTS + 1):
            target, host = await _target(url, resolve)
            http.cookies.clear()
            async with http.stream(
                "GET",
                target,
                headers={
                    "Host": host,
                    "User-Agent": "Mozilla/5.0 (compatible; boardgame-store/1.0)",
                    "Accept": "application/pdf,*/*",
                    "Accept-Encoding": "identity",
                },
                extensions={"sni_hostname": host},
            ) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code in (404, 410):
                    raise DownloadError("GONE")
                if r.status_code != 200:
                    raise DownloadError("UNREACHABLE")
                yield r
                return
    raise DownloadError("UNREACHABLE")


async def _save(r: httpx.Response, path: Path) -> Saved:
    if r.headers.get("content-encoding", "identity").lower() != "identity":
        raise DownloadError("NOT_PDF")  # 压缩内容可能解出很大的文件，不收
    size, head, digest = 0, b"", hashlib.sha256()
    with path.open("wb") as f:
        async for chunk in r.aiter_raw(64 * 1024):
            size += len(chunk)
            if size > MAX_BYTES:
                raise DownloadError("TOO_BIG")
            if len(head) < 5:
                head += chunk[:5]
                if len(head) >= 5 and not head.startswith(b"%PDF-"):
                    raise DownloadError("NOT_PDF")
            digest.update(chunk)
            f.write(chunk)
    if not head.startswith(b"%PDF-"):
        raise DownloadError("NOT_PDF")
    return Saved(size, digest.hexdigest())


async def download_pdf(
    url: str,
    path: Path,
    *,
    resolve: Resolve = _resolve,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Saved:
    """下载到 path；失败时抛 DownloadError 并删掉写了一半的文件。"""
    try:
        async with asyncio.timeout(TOTAL_SECONDS):
            async with _open(url, resolve, transport) as r:
                return await _save(r, path)
    except DownloadError:
        path.unlink(missing_ok=True)
        raise
    except (TimeoutError, httpx.HTTPError, httpx.InvalidURL) as e:
        path.unlink(missing_ok=True)
        raise DownloadError("UNREACHABLE") from e
    except BaseException:
        path.unlink(missing_ok=True)
        raise


async def link_gone(
    url: str,
    *,
    resolve: Resolve = _resolve,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """链接是不是已经失效（404 / 410）。只看响应状态，不读正文；连不上、说不准时返回 False。"""
    if get_settings().agent_web_provider == "mock" and transport is None:
        return False
    try:
        async with asyncio.timeout(PROBE_SECONDS), _open(url, resolve, transport):
            return False
    except DownloadError as e:
        return e.reason == "GONE"
    except TimeoutError, httpx.HTTPError, httpx.InvalidURL:
        return False


async def fetch_rulebook(url: str, path: Path) -> Saved:
    """按 AGENT_WEB_PROVIDER 选真实下载或模拟文件。"""
    if get_settings().agent_web_provider == "mock":
        path.write_bytes(MOCK_PDF)
        return Saved(len(MOCK_PDF), hashlib.sha256(MOCK_PDF).hexdigest())
    return await download_pdf(url, path)
