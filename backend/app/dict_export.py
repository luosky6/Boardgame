"""导出数据字典的内置默认值，供前端打包（S28c，ADR 0016）。

用法：python -m app.dict_export <输出路径>
"""

import json
import sys
from pathlib import Path

from app.plt.dict_defaults import TYPES


def _js(value: str | None) -> str:
    if value is None:
        return "null"
    return "'" + json.dumps(value, ensure_ascii=False)[1:-1].replace("'", "\\'") + "'"


def render() -> str:
    out = [
        "/* 由 make api 从 backend/app/plt/dict_defaults.py 生成，不要手改。i18n-exempt-file */",
        "",
        "/** 类型 → [键值, 中文, 英文, 日文, 颜色]；顺序就是显示顺序 */",
        "export const DEFAULTS = {",
    ]
    blocks = []
    for t in TYPES:
        rows = [
            "    ["
            + ", ".join(_js(v) for v in (x.value, x.label, x.label_en, x.label_ja, x.color))
            + "]"
            for x in t.items
        ]
        blocks.append(f"  '{t.code}': [\n" + ",\n".join(rows) + "\n  ]")
    out.append(",\n".join(blocks))
    out.append("} as const")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("用法：python -m app.dict_export <输出路径>", file=sys.stderr)
        sys.exit(2)
    Path(sys.argv[1]).write_text(render())
