"""S10a 优惠计算纯函数：条件、金额、互斥 / 叠加选择、券分摊（spec §3、§4）。"""

from datetime import date, timedelta

from app.txn.pricing import WORKDAY, Segment, seat_fee
from app.txn.promotions import (
    AMOUNT_OFF,
    BENEFIT,
    HOURS,
    NEW_CUSTOMER,
    PACKAGE,
    PERCENT_OFF,
    TIME_DISCOUNT,
    Candidate,
    CouponConfig,
    CouponSeat,
    Promo,
    SeatInput,
    choose,
    coupon_cuts,
    parse_promotion_config,
    raw_discount,
)
from tests.txn.test_pricing import CLOSE, A, B, cfg, seg

MON = date(2026, 12, 7)


def seat(segs: list[Segment], *, new: bool = False) -> SeatInput:
    fee = seat_fee(segs, config=cfg(), day_type=WORKDAY, close_at=CLOSE)
    return SeatInput(fee, WORKDAY, MON, [s.table_type_id for s in segs], new_customer=new)


def promo(kind: str, stackable: bool = False, **config: object) -> Promo:
    return Promo("p", 1, kind, "测试", stackable, parse_promotion_config(kind, config))


def test_time_discount_only_matching_segment_and_day():
    s = seat([seg(A, 0, 60), seg(B, 60, 120)])  # A 1000 + B 1500 = 2500
    assert s.fee.amount_fen == 2500
    assert raw_discount(promo(TIME_DISCOUNT, pay_pct=80, table_type_ids=[B]), s) == 300
    assert raw_discount(promo(TIME_DISCOUNT, pay_pct=80, weekdays=[6, 7]), s) == 0
    assert raw_discount(promo(TIME_DISCOUNT, pay_pct=80, weekdays=[1]), s) == 500
    assert raw_discount(promo(TIME_DISCOUNT, pay_pct=50, dates=[date(2026, 12, 8)]), s) == 0
    # 特价：B 每小时 900 → 该段付 900/1500
    assert (
        raw_discount(
            promo(TIME_DISCOUNT, mode="SPECIAL", special_hourly_fen=900, table_type_ids=[B]), s
        )
        == 600
    )
    # 特价高于原价不优惠
    assert raw_discount(promo(TIME_DISCOUNT, mode="SPECIAL", special_hourly_fen=2000), s) == 0
    # 加班费不打折：打烊前 30 分钟开始、打烊后 30 分钟结束
    late = seat([Segment(A, CLOSE - timedelta(minutes=60), CLOSE + timedelta(minutes=30))])
    assert late.fee.amount_fen == 1000 + 1500
    assert raw_discount(promo(TIME_DISCOUNT, pay_pct=50), late) == 500


def test_package():
    two = seat([seg(A, 0, 120)])  # 2000
    four = seat([seg(B, 0, 240)])  # 6000（封顶 8000 之内）
    p = promo(PACKAGE, hours=3, price_fen=3000)
    assert raw_discount(p, two) == 0  # 原价更便宜
    assert raw_discount(p, four) == 6000 - (3000 + 1500)
    assert raw_discount(promo(PACKAGE, hours=3, price_fen=3000, table_type_ids=[A]), four) == 0


def test_new_customer():
    s = seat([seg(A, 0, 120)], new=True)
    assert raw_discount(promo(NEW_CUSTOMER, pay_pct=50), s) == 1000
    assert raw_discount(promo(NEW_CUSTOMER, mode="AMOUNT", off_fen=5000), s) == 2000
    assert raw_discount(promo(NEW_CUSTOMER, pay_pct=50), seat([seg(A, 0, 120)])) == 0


def test_choose_exclusive_and_stack():
    b = Candidate(BENEFIT, 300, True)
    t = Candidate(TIME_DISCOUNT, 500, True)
    n = Candidate(NEW_CUSTOMER, 200, False, fixed=True)
    # 默认互斥：取最大
    c = choose(2500, [b, Candidate(TIME_DISCOUNT, 500, False), n])
    assert [x.kind for x in c.items] == [TIME_DISCOUNT] and c.total == 500
    # 可叠加：会员 300，再按比例：500 × 2200 / 2500 = 440
    c = choose(2500, [b, t, n])
    assert [x.kind for x in c.items] == [BENEFIT, TIME_DISCOUNT] and c.amounts == [300, 440]
    # 叠加反而不如单项时取单项
    big = Candidate(PACKAGE, 2000, False)
    assert choose(2500, [b, t, big]).items == [big]
    # 立减类叠加时不缩放
    c = choose(
        1000, [Candidate(TIME_DISCOUNT, 500, True), Candidate(NEW_CUSTOMER, 300, True, fixed=True)]
    )
    assert c.amounts == [500, 300]
    assert choose(0, [b]).total == 0 and choose(1000, []).total == 0


def test_coupon_cuts():
    seats = [
        CouponSeat("a", 3000, 180, discounted=False, all_stackable=True),
        CouponSeat("b", 1000, 60, discounted=True, all_stackable=True),
        CouponSeat("c", 2000, 120, discounted=True, all_stackable=False),
    ]
    amount = CouponConfig(threshold_fen=3000, off_fen=800)
    # 不可叠加的券只算没用优惠的 a
    assert coupon_cuts(AMOUNT_OFF, amount, False, seats) == {"a": 800}
    # 可叠加：a + b，按净额分摊
    assert coupon_cuts(AMOUNT_OFF, amount, True, seats) == {"a": 600, "b": 200}
    assert coupon_cuts(AMOUNT_OFF, CouponConfig(threshold_fen=5000, off_fen=800), True, seats) == {}
    assert coupon_cuts(PERCENT_OFF, CouponConfig(pay_pct=90, max_off_fen=350), True, seats) == {
        "a": 263,
        "b": 87,
    }
    # 抵扣 1 小时：a 3000×60/180 = 1000，b 全部 1000；相同时取先出现的
    assert coupon_cuts(HOURS, CouponConfig(hours=1), True, seats) == {"a": 1000}
    assert coupon_cuts(HOURS, CouponConfig(hours=2), True, seats) == {"a": 2000}
