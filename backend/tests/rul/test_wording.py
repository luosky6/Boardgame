"""讲解起草和规则问答用同一份用词规则（teaching-template.md §5）。"""

from app.rul.service import drafting, whole
from app.rul.wording import WORDING


def test_shared_wording() -> None:
    assert WORDING in whole.SYSTEM
    assert WORDING in drafting.UNITS
