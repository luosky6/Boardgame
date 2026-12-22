"""gam_mechanic_alias：集石机制名称对照表（S28d，GAM-17）

默认对照直接写在这里，不引用应用代码：按名称对应到各门店已有的机制，本店没有的跳过。

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-22 23:55:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0061"
down_revision: str | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 集石名称 → 机制名称
DEFAULTS = {
    "合作": "合作",
    "推理": "推理",
    "拍卖": "拍卖竞价",
    "竞价": "拍卖竞价",
    "工人放置": "工人放置",
    "区域控制": "区域控制",
    "区域影响": "区域控制",
    "卡牌构筑": "卡牌构筑",
    "牌库构筑": "卡牌构筑",
    "骰子": "掷骰",
    "掷骰": "掷骰",
    "引擎构筑": "引擎构建",
    "板块放置": "板块放置",
    "拼放板块": "板块放置",
    "收集": "收集组合",
    "成套收集": "收集组合",
    "卡组构建": "卡牌构筑",
    "牌组构建": "卡牌构筑",
    "掷骰子": "掷骰",
    "骰子投掷": "掷骰",
    "区域多数": "区域控制",
    "区域占领": "区域控制",
    "拍卖/竞价": "拍卖竞价",
    "暗标拍卖": "拍卖竞价",
    "合作游戏": "合作",
    "团队合作": "合作",
    "隐藏角色": "隐藏身份",
    "背叛者": "隐藏身份",
    "交易/谈判": "交易谈判",
    "网络和路线建设": "路线建造",
    "路线建设": "路线建造",
    "版图放置": "板块放置",
    "板块拼放": "板块放置",
    "科技树": "引擎构建",
    "引擎构建": "引擎构建",
    "记忆力": "记忆",
    "组合收集": "收集组合",
    "对抗": "正面对抗",
    "直接对抗": "正面对抗",
    "身份隐藏": "隐藏身份",
    "隐藏身份": "隐藏身份",
    "阵营": "隐藏身份",
    "交易": "交易谈判",
    "谈判": "交易谈判",
    "路线": "路线建造",
    "铺路": "路线建造",
    "记忆": "记忆",
}


def upgrade() -> None:
    op.create_table(
        "mechanic_alias",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("alias", sa.String(length=32), nullable=False),
        sa.Column("term_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("source IN ('GSTONE')", name=op.f("ck_mechanic_alias_source")),
        sa.ForeignKeyConstraint(
            ["term_id"],
            ["gam.vocabulary_term.id"],
            name=op.f("fk_mechanic_alias_term_id_vocabulary_term"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mechanic_alias")),
        sa.UniqueConstraint(
            "store_id", "source", "alias", name=op.f("uq_mechanic_alias_store_id_source_alias")
        ),
        schema="gam",
    )
    op.create_index("ix_mechanic_alias_term", "mechanic_alias", ["term_id"], schema="gam")
    insert = sa.text(
        "INSERT INTO gam.mechanic_alias (id, store_id, source, alias, term_id) "
        "SELECT gen_random_uuid(), store_id, 'GSTONE', :alias, id FROM gam.vocabulary_term "
        "WHERE kind = 'MECHANIC' AND name = :name"
    )
    for alias, name in DEFAULTS.items():
        op.execute(insert.bindparams(alias=alias, name=name))


def downgrade() -> None:
    op.drop_table("mechanic_alias", schema="gam")
