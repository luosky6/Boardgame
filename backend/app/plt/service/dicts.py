"""数据字典（PLT-12，S28c，ADR 0016）：状态、类型的名称和颜色。

- 键值归程序，名称、颜色、排序归店长；只有可扩展类型能新增值。
- 这里只管字典本身。某个值能不能用，由使用方调用 ensure_active 校验。
- 显示用的读取走进程内缓存，写入提交后清除（单进程部署，与实时信号的限制一致，ADR 0008）。
"""

import hashlib
import unicodedata
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import on_commit
from app.core.errors import AppError, Conflict, NotFound
from app.plt.dict_defaults import BY_CODE, EDITABLE, LOCKED
from app.plt.models import SysDictData, SysDictType
from app.plt.service import audit

DEFAULT_COLOR = "gray"

# 可扩展类型的键值格式（小写自动转大写）；使用方的请求模型用它代替固定枚举
DictValue = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9_]{1,16}$")
]
Color = Literal["gray", "brand", "green", "orange", "red", "violet"]


def _plain(v: str) -> str:
    # Cc 控制字符（含换行）、Cf 零宽和方向控制字符、Zl / Zp 行段分隔符
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in v):
        raise ValueError("不能有换行或控制字符")
    return v


Label = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=20),
    AfterValidator(_plain),
]
Translation = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=40), AfterValidator(_plain)
]


class DictItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Label
    label_en: Translation | None = None
    label_ja: Translation | None = None
    color: Color | None = None
    sort: Annotated[int, Field(strict=True, ge=0, le=9999)]
    active: bool
    version: int


class DictItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: DictValue
    label: Label
    label_en: Translation | None = None
    label_ja: Translation | None = None
    color: Color | None = None
    sort: Annotated[int, Field(strict=True, ge=0, le=9999)] = 500


class DictItemReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int


class _Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    value: str
    label: str
    label_en: str | None
    label_ja: str | None
    color: str | None
    active: bool


class DictItemOut(_Item):
    """显示用：不含版本等维护字段。停用的值也返回，旧记录要显示名称。"""


class DictItemManage(_Item):
    type_code: str
    sort: int
    is_system: bool
    required: bool
    version: int


class DictTypeOut(BaseModel):
    code: str
    items: list[DictItemOut]


class DictTypeManage(BaseModel):
    code: str
    name: str
    module: str
    extendable: bool
    color_mode: Literal["EDITABLE", "LOCKED", "NONE"]
    items: list[DictItemManage]


class DictsOut(BaseModel):
    types: list[DictTypeOut]


# ---------- 读取 ----------


@dataclass(frozen=True)
class Snapshot:
    out: DictsOut
    labels: dict[str, dict[str, str]]  # 类型 → 键值 → 中文名
    etag: str


_cache: Snapshot | None = None
_generation = 0


def clear_cache() -> None:
    global _cache, _generation
    _cache = None
    _generation += 1


async def _rows(session: AsyncSession) -> tuple[list[SysDictType], dict[str, list[SysDictData]]]:
    types = list(await session.scalars(select(SysDictType).order_by(SysDictType.sort)))
    items: dict[str, list[SysDictData]] = {t.code: [] for t in types}
    for d in await session.scalars(
        select(SysDictData).order_by(SysDictData.sort, SysDictData.value)
    ):
        items[d.type_code].append(d)
    return types, items


async def snapshot(session: AsyncSession) -> Snapshot:
    global _cache
    if _cache is not None:
        return _cache
    generation = _generation
    types, items = await _rows(session)
    out = DictsOut(
        types=[
            DictTypeOut(code=t.code, items=[DictItemOut.model_validate(d) for d in items[t.code]])
            for t in types
        ]
    )
    digest = hashlib.sha256(out.model_dump_json().encode()).hexdigest()[:32]
    snap = Snapshot(
        out=out,
        labels={t.code: {d.value: d.label for d in items[t.code]} for t in types},
        etag=f'"{digest}"',
    )
    if generation == _generation:  # 读的过程中有人改过：这份可能是旧的，不留
        _cache = snap
    return snap


def default_labels(type_code: str) -> dict[str, str]:
    """代码里的默认中文名，不受店里改名影响。给模型的提示词用：内容要固定。"""
    return {x.value: x.label for x in BY_CODE[type_code].items}


async def labels(session: AsyncSession, type_code: str) -> dict[str, str]:
    """键值 → 中文名（后端通知、助手工具等用）；含停用的值。"""
    return (await snapshot(session)).labels[type_code]


async def label(session: AsyncSession, type_code: str, value: str) -> str:
    """中文名；字典里没有的值返回键值本身。"""
    return (await labels(session, type_code)).get(value, value)


async def ensure_active(session: AsyncSession, type_code: str, value: str) -> None:
    """可扩展类型的值必须在字典里并且启用，否则拒绝。直接读表，不用缓存。"""
    row = await session.scalar(
        select(SysDictData.active).where(
            SysDictData.type_code == type_code, SysDictData.value == value
        )
    )
    if not row:
        raise AppError(
            "PLT_DICT_VALUE_INVALID",
            "这个选项不存在或已停用，请刷新后重新选择",
            details={"type": type_code, "value": value},
        )


async def manage_list(session: AsyncSession) -> list[DictTypeManage]:
    types, items = await _rows(session)
    return [
        DictTypeManage(
            code=t.code,
            name=t.name,
            module=t.module,
            extendable=t.extendable,
            color_mode=t.color_mode,  # type: ignore[arg-type]
            items=[DictItemManage.model_validate(d) for d in items[t.code]],
        )
        for t in types
    ]


# ---------- 修改 ----------


async def _type(session: AsyncSession, code: str) -> SysDictType:
    """锁类型行：同一类型的修改排队，重名检查才可靠。"""
    t = await session.get(SysDictType, code, with_for_update=True)
    if t is None:
        raise NotFound("PLT_DICT_NOT_FOUND", "字典类型或值不存在")
    return t


async def _item(session: AsyncSession, code: str, value: str, version: int) -> SysDictData:
    d = await session.get(SysDictData, (code, value), with_for_update=True)
    if d is None:
        raise NotFound("PLT_DICT_NOT_FOUND", "字典类型或值不存在")
    if d.version != version:
        raise Conflict("PLT_DICT_STALE", "已被别人修改，请刷新后重试")
    return d


async def _check_label(session: AsyncSession, code: str, value: str, label: str) -> None:
    dup = await session.scalar(
        select(SysDictData.value).where(
            SysDictData.type_code == code,
            SysDictData.value != value,
            SysDictData.active,
            SysDictData.label == label,
        )
    )
    if dup is not None:
        raise Conflict(
            "PLT_DICT_LABEL_DUPLICATE", "同一类型里已有相同的中文名称", details={"value": dup}
        )


def _color(t: SysDictType, color: str | None, current: str | None) -> str | None:
    if t.color_mode == EDITABLE:
        return color or DEFAULT_COLOR
    if color != current:
        raise AppError(
            "PLT_DICT_COLOR_LOCKED",
            "这个类型的颜色固定，不能修改" if t.color_mode == LOCKED else "这个类型不使用颜色",
        )
    return current


def _out(d: SysDictData) -> DictItemManage:
    return DictItemManage.model_validate(d)


async def _saved(
    session: AsyncSession,
    d: SysDictData,
    action: str,
    before: DictItemManage | None,
    actor: Principal,
) -> DictItemManage:
    d.updated_at = clock.now()
    await session.flush()
    out = _out(d)
    await audit.record(
        session,
        actor=actor,
        action=action,
        target_type="dict",
        target_id=f"{d.type_code}:{d.value}",
        before=before.model_dump(mode="json") if before else None,
        after=out.model_dump(mode="json"),
    )
    on_commit(session, clear_cache)
    return out


async def create_item(
    session: AsyncSession, code: str, data: DictItemIn, *, actor: Principal
) -> DictItemManage:
    t = await _type(session, code)
    if not t.extendable:
        raise AppError("PLT_DICT_NOT_EXTENDABLE", "这个类型由系统固定，不能新增")
    if await session.get(SysDictData, (code, data.value)) is not None:
        raise Conflict("PLT_DICT_VALUE_EXISTS", "这个键值已经存在；停用的可以重新启用")
    await _check_label(session, code, data.value, data.label)
    d = SysDictData(
        type_code=code,
        value=data.value,
        label=data.label,
        label_en=data.label_en or None,
        label_ja=data.label_ja or None,
        color=_color(t, data.color, None),
        sort=data.sort,
        active=True,
        is_system=False,
        required=False,
        version=1,
    )
    session.add(d)
    return await _saved(session, d, "plt.dict.create", None, actor)


async def update_item(
    session: AsyncSession, code: str, value: str, data: DictItemUpdate, *, actor: Principal
) -> DictItemManage:
    t = await _type(session, code)
    d = await _item(session, code, value, data.version)
    before = _out(d)
    if not data.active and (d.required or (d.is_system and not t.extendable)):
        raise AppError("PLT_DICT_REQUIRED", "系统需要这个值，不能停用")
    if data.active:
        await _check_label(session, code, value, data.label)
    d.color = _color(t, data.color, d.color)
    d.label = data.label
    d.label_en = data.label_en or None
    d.label_ja = data.label_ja or None
    d.sort = data.sort
    d.active = data.active
    d.version += 1
    return await _saved(session, d, "plt.dict.update", before, actor)


async def reset_item(
    session: AsyncSession, code: str, value: str, data: DictItemReset, *, actor: Principal
) -> DictItemManage:
    """恢复默认：名称、颜色、排序、启用都回到内置默认值。店长新增的值没有默认，拒绝。"""
    await _type(session, code)
    d = await _item(session, code, value, data.version)
    defaults = BY_CODE[code].items if code in BY_CODE else ()
    index = next((i for i, x in enumerate(defaults) if x.value == value), None)
    if index is None:
        raise NotFound("PLT_DICT_NO_DEFAULT", "这个值是店内新增的，没有默认值")
    x = defaults[index]
    before = _out(d)
    await _check_label(session, code, value, x.label)
    d.label, d.label_en, d.label_ja, d.color = x.label, x.label_en, x.label_ja, x.color
    d.sort, d.active = (index + 1) * 10, True
    d.version += 1
    return await _saved(session, d, "plt.dict.update", before, actor)
