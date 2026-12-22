"""读上传的表格（S27e）：csv、xlsx 转成一行行文字，交给模型前遮掉收货人、电话、地址。

xlsx 是压缩包：打开前先核对解压后的大小；XML 实体由 defusedxml 拦下（openpyxl 自动使用）。
"""

import csv
import io
import re
import zipfile
from collections.abc import Iterator
from itertools import islice
from pathlib import Path

from openpyxl import load_workbook

MAX_UNPACKED = 50 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLS = 30
CELL_CHARS = 100

HIDDEN = "（已隐藏）"
_PERSONAL = re.compile(
    r"收货|收件|联系人|姓名|电话|手机|地址|微信号|买家|phone|mobile|address|recipient|receiver|buyer",
    re.IGNORECASE,
)
_MOBILE = re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)")


class Unreadable(Exception):
    pass


Row = list[str]


def _cell(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        v = f"{v:.10g}"  # 浮点误差：128.00000000000001 → 128
    return " ".join(str(v).split())


def _csv(path: Path) -> Iterator[Row]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "gb18030"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise Unreadable("文字编码认不出")
    first = text.split("\n", 1)[0]
    sep = max(",\t;", key=first.count)
    yield from csv.reader(io.StringIO(text), delimiter=sep)


def _xlsx(path: Path, sheet: int) -> tuple[list[Row], list[str]]:
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
            raise Unreadable("表格解压后太大")
    # 存盘的文件名没有扩展名，openpyxl 按路径打开会拒绝，所以交给它打开的文件
    with path.open("rb") as f:
        book = load_workbook(f, read_only=True, data_only=True, keep_links=False)
        names = [w.title for w in book.worksheets]
        if not 0 <= sheet < len(names):
            raise Unreadable("没有这张工作表")
        rows = book.worksheets[sheet].iter_rows(
            values_only=True, max_row=MAX_ROWS, max_col=MAX_COLS
        )
        return [[_cell(v) for v in r] for r in rows], names


def hide_personal(rows: list[Row]) -> list[Row]:
    """表头是收货人、电话、地址的列整列隐藏；"收货地址：…"这种一格一项的，隐藏它和右边的格子；
    其余位置的手机号遮住。"""
    out: list[Row] = []
    hidden: set[int] = set()
    for row in rows:
        marks = {i for i, c in enumerate(row) if _PERSONAL.search(c)}
        row = [HIDDEN if i in hidden and c else c for i, c in enumerate(row)]
        if marks:
            if sum(bool(c) for c in row) >= 4 and all(len(row[i]) <= 12 for i in marks):
                hidden |= marks  # 表头
            else:
                first = min(marks)
                row = [HIDDEN if i >= first and c else c for i, c in enumerate(row)]
        out.append([_MOBILE.sub(HIDDEN, c) for c in row])
    return out


def read(path: Path, name: str, sheet: int) -> tuple[list[tuple[int, str]], list[str]]:
    """返回（行号，用 | 隔开的内容）和工作表名字；空行跳过。同步函数，放到线程里跑。"""
    try:
        if name.lower().endswith(".csv"):
            rows = [[_cell(c) for c in r[:MAX_COLS]] for r in islice(_csv(path), MAX_ROWS)]
            names: list[str] = []
        else:
            rows, names = _xlsx(path, sheet)
    except Unreadable:
        raise
    except Exception as e:  # 损坏的文件会抛出各种错误（zip、XML、openpyxl 自己的）
        raise Unreadable("文件损坏或格式不对") from e
    lines = []
    for n, row in enumerate(hide_personal(rows), 1):
        cells = [c[:CELL_CHARS].replace("|", "/") for c in row]
        while cells and not cells[-1]:
            cells.pop()
        if cells:
            lines.append((n, " | ".join(cells)))
    return lines, names
