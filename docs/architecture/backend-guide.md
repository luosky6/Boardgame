# 后端写法约定

> 状态：生效 · 更新：2026-12-24 · 关联：G6、G8 · SPEC §7
> 模块边界和依赖方向见 [overview.md](overview.md) §2、§3，接口约定见 [api-conventions.md](api-conventions.md)。本文只写代码怎么放、用什么现成的东西。

## 1. 代码放在哪里

每个模块在 `backend/app/<模块>/`，使用自己的 PostgreSQL schema：

| 文件 | 内容 |
|---|---|
| `models.py` | 表 |
| `schemas.py` | Pydantic v2 模型 |
| `service/` | **唯一的对外接口**，在 `service/__init__.py` 的 `__all__` 中导出 |
| `api.py` | 路由 |
| `hooks.py` | 事件订阅 |
| `jobs.py` | 定时任务 |
| `domain` | 纯规则 |

判断顺序：
1. 先看哪个模块"拥有"要改的那张表，代码就放在那个模块里。
2. 如果需要别的模块的数据，就调用对方 `service` 里已经导出的函数。
3. 对方没有提供需要的函数时，停下来问，不要自己去 import 对方的内部实现。
4. 如果是"某件事发生之后，另一个模块要跟着做点什么"，用事件解决，不要直接调用对方。

## 2. 现成的基础设施（不要自己再造）

| 需求 | 用法 | 参考 |
|---|---|---|
| 事务 | `async with UnitOfWork() as s:` | 任意模块的 `api.py` |
| 幂等 | `plt.service.idempotency.respond(...)`，或者模块内已有的 `_idem` 包装 | `backend/app/str/api.py`、`backend/app/mbr/api.py` |
| 审计 | `audit.record(session, actor=, action=, target_type=, target_id=, reason=, before=, after=)` | `mbr/service/points.py` |
| 发布事件 | `events.publish(session, type, payload, entity_refs=, actor=, source_type=)`，并登记到 [events.md](events.md) | `gam/service/ratings.py` |
| 订阅事件 | 在模块的 `hooks.py` 中使用 `@subscribe("<模块>.<用途>", "EVENT")`；处理函数必须幂等 | `mbr/hooks.py` |
| 定时任务 | 在模块的 `jobs.py` 中使用 `@scheduler.job("<名>", every=timedelta(...))`，由数据库锁防止重复执行 | `mbr/jobs.py` |
| 可配置规则 | `config.get(...)` / `config.publish(...)`（带版本和生效时间） | `mbr/service/points.py` 的 `get_settings` |
| 权限 | `require_permission("<模块>.<资源>.<动作>")`；新增权限点要先问 | [permissions.md](../domain/permissions.md) |
| 并发串行 | 行锁，或者 `pg_advisory_xact_lock`（按用户或资源加锁） | `mbr/service/points.py` 的 `_lock` |

## 3. 写操作

- 幂等键的用法见接口约定 §4。事件订阅者和定时任务用业务唯一键（如 `source_key`）保证幂等，重复执行不能产生第二条记录。
- 活跃状态的唯一性用数据库约束保证（部分唯一索引）。并发场景要加行锁或咨询锁。
- 敏感操作写审计日志。审计里不放个人资料，也不放大块二进制数据。
- 需要原因的操作，请求体要带 `reason` 字段，长度 1~200 字。

## 4. 迁移

- 用 `make migration module=<模块> name=<说明>` 生成迁移，生成后必须人工审查。
- 迁移按编号链式排列（`revision` / `down_revision`）。新迁移接在当前 head 后面，不能分叉。
- 每个迁移都必须既能升级，也能降级。

## 5. 测试和代码风格

- 测试放在 `backend/tests/<模块>/`，用 pytest，并复用各模块的 `helpers.py`。
- 每个验收用例都要有自动化测试。测试的说明文字里写上用例编号，例如 `（S4-AC-03）`，由 `scripts/ac_trace.py` 追溯覆盖情况。
- 代码风格用 ruff（`ruff check`、`ruff format`），只格式化你改过的 Python 文件。
