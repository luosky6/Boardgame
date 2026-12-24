"""测试用的小 PDF：英文文字页、没有文字的页，可带复制限制或打开密码（标准 40 位 RC4）。"""

import hashlib
import struct

_PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")
_ID = b"0123456789abcdef"


def _rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    out = bytearray()
    i = j = 0
    for c in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(c ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def make(
    pages: list[str],
    *,
    no_copy: bool = False,
    password: str = "",
    images: dict[int, list[tuple[int, int, int, int]]] | None = None,
    form: str = "",
    rotate: int = 0,
) -> bytes:
    """pages 每项一页，按行画出；空字符串是没有文字的页（扫描页）。

    images：第几页（从 1 数）放哪些灰色图片，(左, 下, 宽, 高)，整页是 595 × 842。
    form：图片改为画在组合图形里，这是放置图形的矩阵，如 "2 0 0 2 0 0"。rotate：每页的旋转角度。
    """
    key = b""
    encrypt = b""
    if no_copy or password:
        perm = -4 & ~(1 << 4 if no_copy else 0)
        user = (password.encode() + _PAD)[:32]
        owner = _rc4(hashlib.md5((b"owner" + _PAD)[:32]).digest()[:5], user)
        key = hashlib.md5(user + owner + struct.pack("<i", perm) + _ID).digest()[:5]
        encrypt = (
            f"<< /Filter /Standard /V 1 /R 2 /P {perm} "
            f"/O <{owner.hex()}> /U <{_rc4(key, _PAD).hex()}> >>"
        ).encode()
    objs: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b""]
    objs[2] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    kids = []
    for n, text in enumerate(pages, start=1):
        lines = [
            x.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            for x in text.splitlines()
        ]
        body = "BT /F1 10 Tf 40 780 Td 14 TL " + " ".join(f"({x}) Tj T*" for x in lines) + " ET"
        drawn = " ".join(
            f"q {w} 0 0 {h} {x} {y} cm BI /W 1 /H 1 /CS /G /BPC 8 ID \x80 EI Q"
            for x, y, w, h in (images or {}).get(n, [])
        )
        used = ""
        if form and drawn:
            objs.append(
                b"<< /Type /XObject /Subtype /Form /BBox [0 0 595 842] /Length %d >>"
                b"\nstream\n%s\nendstream" % (len(drawn), drawn.encode("latin-1"))
            )
            used = f" /XObject << /X1 {len(objs)} 0 R >>"
            drawn = f"q {form} cm /X1 Do Q"
        data = f"{drawn} {body}".strip().encode("latin-1")
        if key:
            data = _rc4(
                hashlib.md5(key + struct.pack("<I", len(objs) + 1)[:3] + b"\0\0").digest()[:10],
                data,
            )
        objs.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data))
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objs)} 0 R "
            f"/Rotate {rotate} /Resources << /Font << /F1 3 0 R >>{used} >> >>".encode()
        )
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    if encrypt:
        objs.append(encrypt)
    out = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    at = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % x for x in offsets)
    extra = b" /Encrypt %d 0 R /ID [<%s> <%s>]" % (
        len(objs),
        _ID.hex().encode(),
        _ID.hex().encode(),
    )
    tail = b"trailer\n<< /Size %d /Root 1 0 R%s >>\nstartxref\n%d\n%%%%EOF\n"
    return out + tail % (len(objs) + 1, extra if encrypt else b"", at)


BOOK = [
    "Goal\nThe first player to build 5 lighthouses wins the game.\n"
    "Loading\nEach turn you may load up to 3 crates onto your ship.\n"
    "Docking fee\nPay 2 coins to the owner when you dock at a foreign pier.",
    "Storm\nWhen a storm is rolled every ship moves back 4 spaces but keeps its cargo.\n"
    "End phase\nDiscard down to 6 cards and then refill the market to 8 slots.",
]
