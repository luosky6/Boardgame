"""S5a-AC-01：计费引擎表驱动测试（billing-rules §2）。金额与手算一致，每个玩家只舍入一次。"""

from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.txn.pricing import (
    HOLIDAY,
    WORKDAY,
    PricingConfig,
    PricingError,
    Segment,
    day_type_of,
    seat_fee,
)

A, B, C = "type-a", "type-b", "type-c"  # 桌型
T0 = datetime(2026, 12, 7, 6, 0, tzinfo=UTC)  # 周一 14:00（上海）
CLOSE = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)  # 次日 02:00 打烊


def cfg(**over: object) -> PricingConfig:
    base: dict[str, object] = {
        "start_minutes": 60,
        "rounding": {"mode": "BLOCK", "block_minutes": 30, "grace_minutes": 5},
        "overtime": {"mode": "HOURLY", "hourly_fen": 3000},
        "rates": {
            WORKDAY: {
                A: {"hourly_fen": 1000, "cap_fen": 5000},
                B: {"hourly_fen": 1500, "cap_fen": 8000},
                C: {"hourly_fen": 1200, "cap_fen": None},
            },
            HOLIDAY: {
                A: {"hourly_fen": 1300, "cap_fen": 6000},
                B: {"hourly_fen": 2000, "cap_fen": 9000},
                C: {"hourly_fen": 1500, "cap_fen": None},
            },
        },
    }
    base.update(over)
    return PricingConfig.model_validate(base)


def seg(t: str, start_min: float, end_min: float) -> Segment:
    return Segment(t, T0 + timedelta(minutes=start_min), T0 + timedelta(minutes=end_min))


def fee(segs: list[Segment], config: PricingConfig | None = None, **kw: object) -> int:
    opts: dict[str, object] = {"day_type": WORKDAY, "close_at": CLOSE}
    opts.update(kw)
    return seat_fee(segs, config=config or cfg(), **opts).amount_fen  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("minutes", "expected", "why"),
    [
        (0, 1000, "零时长也收起步 60 分钟"),
        (25, 1000, "不满起步按起步"),
        (60, 1000, "正好起步"),
        (64, 1000, "超出 4 分钟 < 宽限 5，舍去"),
        (65, 1500, "超出 5 分钟 ≥ 宽限，补足到 30 分钟"),
        (90, 1500, "超出 30 分钟，整块"),
        (94, 1500, "超出 34：余数 4 < 宽限，舍去"),
        (96, 2000, "超出 36：余数 6，补到 60"),
        (300.9, 5000, "300 分钟（秒数不计）= 5000，未超封顶"),
        (420, 5000, "7 小时 7000 超过封顶 5000"),
    ],
)
def test_start_rounding_grace_cap(minutes: float, expected: int, why: str) -> None:
    assert fee([seg(A, 0, minutes)]) == expected, why


def test_minute_mode_prorates_and_rounds_once() -> None:
    c = cfg(rounding={"mode": "MINUTE", "grace_minutes": 3}, start_minutes=30)
    assert fee([seg(A, 0, 32)], c) == 500  # 超出 2 < 宽限 3：按 30 分钟
    # 77 分钟 × 1000/60 = 1283.33 → 1283（只在最后舍入一次）
    assert fee([seg(A, 0, 77)], c) == 1283
    # 两段：A 40 分钟 + B 41 分钟 = 666.67 + 1025 = 1691.67 → 1692（不是 667 + 1025）
    assert fee([seg(A, 0, 40), seg(B, 40, 81)], c) == 1692


def test_move_between_table_types_uses_highest_cap() -> None:
    # A 3 小时（3000）+ B 4 小时（6000）= 9000，A 封顶 5000、B 封顶 8000 → 取最高 8000
    assert fee([seg(A, 0, 180), seg(B, 180, 420)]) == 8000
    # 经过不封顶的桌型 C：不封顶
    assert fee([seg(A, 0, 300), seg(C, 300, 600)]) == 5000 + 6000


def test_start_padding_goes_to_first_segment_and_rounding_to_last() -> None:
    r = seat_fee([seg(A, 0, 20), seg(B, 20, 40)], config=cfg(), day_type=WORKDAY, close_at=CLOSE)
    assert [s.minutes for s in r.segments] == [40, 20]  # 起步补足 20 分钟计入第一段
    assert r.amount_fen == round(40 * 1000 / 60 + 20 * 1500 / 60)
    r = seat_fee([seg(A, 0, 50), seg(B, 50, 70)], config=cfg(), day_type=WORKDAY, close_at=CLOSE)
    assert [s.minutes for s in r.segments] == [50, 40]  # 超出 10 补到 30，计入最后一段


def test_overtime_hourly_not_capped() -> None:
    close = T0 + timedelta(hours=8)
    # 正常 8 小时封顶 5000；加班 90 分钟 × 3000/60 = 4500，不受封顶
    r = seat_fee([seg(A, 0, 570)], config=cfg(), day_type=WORKDAY, close_at=close)
    assert (r.overtime_minutes, r.capped, r.amount_fen) == (90, True, 9500)


def test_overtime_fixed_and_none() -> None:
    close = T0 + timedelta(hours=2)
    fixed = cfg(overtime={"mode": "FIXED", "fixed_fen": 2000})
    assert fee([seg(A, 0, 130)], fixed, close_at=close) == 2000 + 2000
    # 不单独计价：打烊后的时间按正常时长算（150 分钟 → 超出 90，整块 = 150 分钟）
    none = cfg(overtime={"mode": "NONE"})
    assert fee([seg(A, 0, 150)], none, close_at=close) == 2500


def test_only_overtime_has_no_start_fee() -> None:
    close = T0
    assert fee([seg(A, 10, 40)], close_at=close) == 1500  # 30 分钟加班，不收起步


def test_not_open_day_has_no_overtime() -> None:
    assert fee([seg(A, 0, 120)], close_at=None) == 2000


def test_holiday_rates_and_calendar() -> None:
    assert fee([seg(A, 0, 120)], day_type=HOLIDAY) == 2600
    sat, mon = date(2026, 12, 12), date(2026, 12, 7)
    assert day_type_of(sat, {}) == HOLIDAY
    assert day_type_of(mon, {}) == WORKDAY
    assert day_type_of(mon, {mon: HOLIDAY}) == HOLIDAY  # 法定节假日
    assert day_type_of(sat, {sat: WORKDAY}) == WORKDAY  # 调休上班日


def test_missing_rate_and_bad_config() -> None:
    with pytest.raises(PricingError):
        fee([seg("unknown", 0, 60)])
    assert cfg().missing([A, "x"]) == [(WORKDAY, "x"), (HOLIDAY, "x")]
    with pytest.raises(ValidationError):
        cfg(rounding={"mode": "BLOCK", "block_minutes": 10, "grace_minutes": 10})
    with pytest.raises(ValidationError):
        PricingConfig.model_validate({"rates": {WORKDAY: {A: {"hourly_fen": 12.5}}}})
    with pytest.raises(ValidationError):
        PricingConfig.model_validate({"rates": {WORKDAY: {A: {"hourly_fen": 100}}}, "x": 1})
