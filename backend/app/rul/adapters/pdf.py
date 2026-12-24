"""读 PDF（S24c）：每页文字、复制限制、挑出扫描页。用 pypdfium2，全程在本机。

pdfium 不能多线程同时调用，所有操作共用一把锁；调用方放到线程里执行，不堵事件循环。
"""

import ctypes
import io
import re
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image

MIN_CHARS = 20  # 少于这么多字的页按扫描页处理（占位）
MAX_PAGES = 200
# 有文字的页里，占整页 10% 以上、90% 以下的图片要店长核对（占位，用户 2026-12-24 确认）；
# 再小的多是图标和示意图，再大的是铺满整页的底图。坐标是千分比，所以整页是 1,000,000
MIN_PICTURE, MAX_PICTURE = 100_000, 900_000
COPY_BIT = 1 << 4  # PDF 规范的第 5 位：复制文字和图片

_lock = threading.Lock()


class PdfError(Exception):
    """reason：PASSWORD 有打开密码 / BROKEN 打不开 / TOO_LONG 页数太多。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class PdfInfo:
    pages: int
    scanned: tuple[int, ...]  # 读不出文字的页，从 1 数
    copy_limited: bool
    texts: tuple[str, ...]


def _open(path: Path) -> pdfium.PdfDocument:
    try:
        return pdfium.PdfDocument(path)
    except pdfium.PdfiumError as e:
        locked = getattr(e, "err_code", None) == raw.FPDF_ERR_PASSWORD
        raise PdfError("PASSWORD" if locked else "BROKEN") from e


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u0000", "")
    # 换行处的软连字符：pdfium 用 U+FFFE 或 U+0002 表示，去掉后单词才连得上
    text = re.sub("[\ufffe\u0002]\n?", "", text)
    return unicodedata.normalize("NFC", text).strip()


def read(path: Path) -> PdfInfo:
    with _lock:
        doc = _open(path)
        try:
            n = len(doc)
            if not n:
                raise PdfError("BROKEN")
            if n > MAX_PAGES:
                raise PdfError("TOO_LONG")
            limited = not raw.FPDF_GetDocPermissions(doc) & COPY_BIT
            texts = []
            for i in range(n):
                page = doc[i]
                try:
                    area = page.get_textpage()
                    try:
                        texts.append(_clean(area.get_text_bounded()))
                    finally:
                        area.close()
                finally:
                    page.close()
        except pdfium.PdfiumError as e:
            raise PdfError("BROKEN") from e
        finally:
            doc.close()
    scanned = tuple(
        i for i, t in enumerate(texts, start=1) if sum(c.isalnum() for c in t) < MIN_CHARS
    )
    return PdfInfo(n, scanned, limited, tuple(texts))


def _box(page: pdfium.PdfPage, o: pdfium.PdfObject) -> list[int]:
    """图片在页面上的位置，千分比，左上角为原点，和截图用的坐标一致（已算上页面旋转和裁切）。"""
    x1, y1, x2, y2 = o.get_bounds()
    spots = [(x1, y1), (x1, y2), (x2, y1), (x2, y2)]
    form = o.container
    while form is not None:  # 嵌在组合图形里的，坐标是相对那个图形的
        m = form.get_matrix()
        spots = [m.on_point(x, y) for x, y in spots]
        form = form.container
    xs, ys = [], []
    for x, y in spots:
        dx, dy = ctypes.c_int(), ctypes.c_int()
        if not raw.FPDF_PageToDevice(page, 0, 0, 1000, 1000, 0, x, y, dx, dy):
            raise pdfium.PdfiumError("Failed to convert coordinates.")
        xs.append(min(max(dx.value, 0), 1000))
        ys.append(min(max(dy.value, 0), 1000))
    return [min(xs), min(ys), max(xs), max(ys)]


def _size(box: list[int]) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


def _inside(a: list[int], b: list[int]) -> bool:
    return a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]


def pictures(path: Path, pages: list[int]) -> dict[int, list[list[int]]]:
    """这些页里面积较大的图片：表格可能是图片，文字层里读不到。整个落在另一张里的不重复列。"""
    out: dict[int, list[list[int]]] = {}
    with _lock:
        doc = _open(path)
        try:
            for n in pages:
                page = doc[n - 1]
                try:
                    boxes = [_box(page, o) for o in page.get_objects([raw.FPDF_PAGEOBJ_IMAGE])]
                finally:
                    page.close()
                kept: list[list[int]] = []
                for b in sorted(boxes, key=_size, reverse=True):
                    if MIN_PICTURE <= _size(b) < MAX_PICTURE and not any(
                        _inside(b, k) for k in kept
                    ):
                        kept.append(b)
                if kept:
                    out[n] = sorted(kept, key=lambda b: (b[1], b[0]))
        except pdfium.PdfiumError as e:
            raise PdfError("BROKEN") from e
        finally:
            doc.close()
    return out


def _shoot(path: Path, spots: list[tuple[int, list[int] | None]]) -> list[Image.Image]:
    """把页或页里的一块画成图片；坐标是千分比，四周多留一点。"""
    with _lock:
        doc = _open(path)
        shots = []
        try:
            for n, box in spots:
                page = doc[n - 1]
                try:
                    # 长边约 2000 像素，小字也看得清
                    scale = 2000 / max(page.get_size())
                    shot = page.render(scale=scale).to_pil().convert("RGB")
                finally:
                    page.close()
                if box is not None:
                    w, h = shot.size
                    x1, y1, x2, y2 = box
                    shot = shot.crop(
                        (
                            max(x1 - 10, 0) * w // 1000,
                            max(y1 - 10, 0) * h // 1000,
                            min(x2 + 10, 1000) * w // 1000,
                            min(y2 + 10, 1000) * h // 1000,
                        )
                    )
                shots.append(shot)
        except pdfium.PdfiumError as e:
            raise PdfError("BROKEN") from e
        finally:
            doc.close()
    return shots


def images(path: Path, spots: list[tuple[int, list[int] | None]]) -> bytes:
    """把指定的页或图块合成一份新 PDF 送去识别：不带原文件的其他页和隐藏内容。"""
    shots = _shoot(path, spots)
    out = io.BytesIO()
    shots[0].save(out, "PDF", save_all=True, append_images=shots[1:], quality=85)
    return out.getvalue()


def picture(path: Path, page: int, box: list[int]) -> bytes:
    """页里的一块，给店长对照用（JPEG）。"""
    out = io.BytesIO()
    _shoot(path, [(page, box)])[0].save(out, "JPEG", quality=85)
    return out.getvalue()
