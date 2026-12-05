"""S1-AC-10：金额只接受整数分，时间必须带时区。"""

from datetime import UTC, datetime, timedelta, timezone
from fractions import Fraction

import pytest
from pydantic import BaseModel, ValidationError

from app.core import clock
from app.core.money import Fen, apply_rate, format_cny, prorate, round_half_up


class _Body(BaseModel):
    amount_fen: Fen


def test_fen_rejects_float_and_string():
    assert _Body(amount_fen=1250).amount_fen == 1250
    with pytest.raises(ValidationError):
        _Body(amount_fen=12.5)
    with pytest.raises(ValidationError):
        _Body(amount_fen=12.0)
    with pytest.raises(ValidationError):
        _Body(amount_fen="1250")


def test_round_half_up():
    assert round_half_up(Fraction(5, 2)) == 3
    assert round_half_up(Fraction(-5, 2)) == -3
    assert round_half_up(Fraction(249, 100)) == 2


def test_prorate_rounds_per_line():
    # 每小时 1999 分，按 25 分钟折算：1999 × 25 / 60 = 832.916… → 833
    assert prorate(1999, 25, 60) == 833
    # 刚好 .5 时进位
    assert prorate(1, 1, 2) == 1
    with pytest.raises(TypeError):
        prorate(19.99, 25, 60)  # type: ignore[arg-type]
    with pytest.raises(ZeroDivisionError):
        prorate(100, 1, 0)


def test_apply_rate_requires_fraction():
    assert apply_rate(1999, Fraction(8, 10)) == 1599
    with pytest.raises(TypeError):
        apply_rate(1999, 0.8)  # type: ignore[arg-type]


def test_format_cny():
    assert format_cny(12345) == "¥123.45"
    assert format_cny(-500) == "-¥5.00"
    assert format_cny(7) == "¥0.07"


def test_ensure_utc_rejects_naive_and_converts():
    with pytest.raises(ValueError):
        clock.ensure_utc(datetime(2026, 12, 5, 12, 0))
    shanghai = timezone(timedelta(hours=8))
    assert clock.ensure_utc(datetime(2026, 12, 5, 20, 0, tzinfo=shanghai)) == datetime(
        2026, 12, 5, 12, 0, tzinfo=UTC
    )


def test_frozen_clock():
    frozen = clock.FrozenClock(datetime(2026, 12, 5, 12, 0, tzinfo=UTC))
    clock.set_clock(frozen)
    try:
        assert clock.now() == datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
        frozen.advance(timedelta(minutes=30))
        assert clock.now().minute == 30
        assert clock.to_display(clock.now()).hour == 20
    finally:
        clock.reset_clock()
