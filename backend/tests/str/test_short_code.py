"""桌位简称：访客编号前缀（core-flow R35，S4 spec §4.2）。"""

import pytest

from app.core.db import UnitOfWork
from app.core.errors import Conflict
from app.str import service
from app.str.domain import short_code
from app.str.schemas import TableIn, TableUpdate
from tests.str.helpers import ACTOR, make_store_with_table


@pytest.mark.parametrize(
    ("code", "short_name", "expected"),
    [
        ("T001", None, "T1"),
        ("T010", None, "T10"),
        ("A03", None, "A3"),
        ("T000", None, "T0"),
        ("窗边", None, "窗边"),
        ("T1A", None, "T1A"),
        ("T001", "W1", "W1"),
    ],
)
def test_short_code(code, short_name, expected):
    assert short_code(code, short_name) == expected


async def test_short_name_saved_and_exposed():
    tt, table = await make_store_with_table()
    assert table.short_name is None and table.short_code == "T1"
    async with UnitOfWork() as s:
        out = await service.update_table(
            s,
            table.id,
            TableUpdate(
                code="T001", short_name="W1", capacity=4, table_type_id=tt.id, version=table.version
            ),
            actor=ACTOR,
        )
    assert out.short_name == "W1" and out.short_code == "W1"


async def test_short_code_collision_rejected():
    """T01 去前导零后是 T1，与 T001 撞车；简称 T1 同样撞车。"""
    tt, table = await make_store_with_table()
    for data in (
        TableIn(code="T01", capacity=4, table_type_id=tt.id),
        TableIn(code="T002", short_name="T1", capacity=4, table_type_id=tt.id),
    ):
        with pytest.raises(Conflict) as exc:
            async with UnitOfWork() as s:
                await service.create_table(s, data, actor=ACTOR)
        assert exc.value.code == "STR_SHORT_NAME_TAKEN"
    # 自己改简称不会和自己撞车
    async with UnitOfWork() as s:
        out = await service.update_table(
            s,
            table.id,
            TableUpdate(
                code="T001", short_name="T1", capacity=4, table_type_id=tt.id, version=table.version
            ),
            actor=ACTOR,
        )
    assert out.short_code == "T1"


def test_short_name_rejects_dash():
    with pytest.raises(ValueError):
        TableIn(
            code="T003",
            short_name="T-3",
            capacity=4,
            table_type_id="00000000-0000-0000-0000-000000000000",
        )
