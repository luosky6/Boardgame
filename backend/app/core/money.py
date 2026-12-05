"""金额：一律用整数"分"，禁止浮点（CLAUDE.md 硬性规则 3）。

- API 和模型中的金额字段使用 `Fen` 类型，传入小数会校验失败。
- 需要按比例折算时，用 `prorate()` 在整数和有理数上计算，最后按行四舍五入到分。
"""

from fractions import Fraction
from typing import Annotated

from pydantic import Strict

# Pydantic 严格整数：拒绝 12.5、"12" 之类的输入
Fen = Annotated[int, Strict()]


def _check_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} 必须是整数（单位：分），收到 {type(value).__name__}")
    return value


def round_half_up(value: Fraction) -> int:
    """四舍五入到整数分（0.5 远离零）。"""
    sign = -1 if value < 0 else 1
    magnitude = abs(value)
    floor = magnitude.numerator // magnitude.denominator
    remainder = magnitude - floor
    return sign * (floor + (1 if remainder >= Fraction(1, 2) else 0))


def prorate(amount_fen: int, numerator: int, denominator: int) -> int:
    """amount × numerator ÷ denominator，结果四舍五入到分。

    例如每小时价格按分钟折算：prorate(hourly_fen, minutes, 60)。
    """
    _check_int(amount_fen, "amount_fen")
    _check_int(numerator, "numerator")
    _check_int(denominator, "denominator")
    if denominator == 0:
        raise ZeroDivisionError("denominator 不能为 0")
    return round_half_up(Fraction(amount_fen * numerator, denominator))


def apply_rate(amount_fen: int, rate: Fraction) -> int:
    """按比例（例如 8 折 = Fraction(8, 10)）计算并四舍五入到分。比例必须是有理数。"""
    _check_int(amount_fen, "amount_fen")
    if not isinstance(rate, Fraction):
        raise TypeError("rate 必须是 Fraction，不能用浮点数")
    return round_half_up(amount_fen * rate)


def format_cny(amount_fen: int) -> str:
    """展示用：12345 → "¥123.45"，-500 → "-¥5.00"。"""
    _check_int(amount_fen, "amount_fen")
    sign = "-" if amount_fen < 0 else ""
    yuan, fen = divmod(abs(amount_fen), 100)
    return f"{sign}¥{yuan}.{fen:02d}"
