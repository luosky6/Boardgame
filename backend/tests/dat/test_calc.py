"""店铺状况纯计算。"""

from datetime import UTC, datetime, timedelta

from app.dat.service import calc

T = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
H = timedelta(hours=1)


def test_overlap_and_clip():
    assert calc.overlap((T, T + 2 * H), (T + H, T + 3 * H)) == 3600
    assert calc.overlap((T, T + H), (T + 2 * H, T + 3 * H)) == 0
    windows = [(T, T + H), (T + 2 * H, T + 3 * H)]
    assert calc.clipped_seconds([(T - H, T + 4 * H)], windows) == 7200


def test_ratio_mean_median():
    assert calc.ratio(1, 0) is None
    assert calc.ratio(1, 3) == 0.3333
    assert calc.mean([]) is None and calc.median([]) is None
    assert calc.median([3, 1, 2]) == 2 and calc.median([1, 2, 3, 10]) == 2.5


def test_curve_points_half_open():
    pts = calc.curve([(T, T + 30 * timedelta(minutes=1))], (T - timedelta(minutes=15), T + H))
    assert [v for _, v in pts] == [0, 1, 1, 0, 0]
