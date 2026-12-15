# 0011 应用用受限的运行时数据库账号，只追加由数据库强制

- 状态：已采纳（2026-12-14 用户决定修复安全审查 H2）
- 日期：2026-12-14
- 关联：CLAUDE.md 硬性规则 1、4；ADR 0002、0007、0010；PLT-01、MBR-05、TXN；[erd.md](../erd.md) 总则

## 背景
安全审查发现：

1. "资金流水只能追加"（硬性规则 4）在数据库层只有 `plt.audit_log` 一张表有触发器；储值账本、订单行等只靠代码约定。
2. 后端用 `POSTGRES_USER` 连库，这个账号是 PostgreSQL 超级用户，也拥有所有表：一个代码缺陷、一次误操作，或者一处注入，都能改写资金流水、删掉审计日志，甚至删掉触发器本身。
3. 模块之间"只能读写自己的表"由 import-linter 在代码层检查，数据库层不设限。这一点本 ADR 不改。

## 候选方案
1. **只加触发器**：改动小；拥有者和超级用户都能删掉触发器，防不住拿到应用连接的人。
2. **触发器 + 应用连接后 `SET ROLE` 到受限角色**：不用再管理一份密码；但连接本身仍是超级用户，`RESET ROLE` 一句就能退回去，只能防代码缺陷。
3. **触发器 + 独立登录的运行时账号**：多一份密码要管理；应用连接本身就没有权限，删不掉触发器，也改不了表结构。
4. **每个模块一个数据库账号**：能在数据库层强制模块边界；但模块化单体共用一个连接池和事务，跨模块的同步调用要在同一个事务里完成，做不到。

## 决定
采用方案 3：

- **只追加的事实写在迁移里**：资金类表挂 `plt.forbid_modification()` 触发器。迁移 0048 处理 `mbr.wallet_ledger`、`entitlement_redemption`、`benefit_version`（UPDATE / DELETE），以及 `points_ledger`（只拦 UPDATE：注销时按 privacy §3 删除积分明细）；迁移 0049 处理 `txn.order_line`、`payment_allocation`。`refund`、`payment` 有状态流转，不在其列。
- **两个账号**：拥有者 `POSTGRES_USER` 只用于迁移、授权、备份和恢复；应用运行时用 `APP_DB_USER`（默认 `boardgame_app`，密码 `APP_DB_PASSWORD`）连库（`Settings.runtime_database_url`）。
- **授权从触发器推导**：`python -m app.dbtools grant-runtime` 建立运行时账号或更新它的密码，然后授权：
  - 不是超级用户，不能建库、不能建角色；
  - 各模块 schema 有 USAGE，所有表有增删改查，序列有 USAGE / SELECT；
  - 迁移记录表只读，`public` schema 没有 CREATE；
  - 挂了 `forbid_modification` 触发器的表，按触发器收回对应的 UPDATE / DELETE。

  这个命令可以重复执行，容器启动时在 `alembic upgrade head` 之后自动执行，所以新表也会得到授权。
- **启动检查**：`APP_ENV=prod` 时 `APP_DB_PASSWORD` 必须至少 16 个字符。连上数据库后还要确认当前账号不是超级用户、不能改审计日志，否则拒绝启动。dev、test 不设 `APP_DB_PASSWORD` 时，应用继续用拥有者账号。
- **备份不带权限**：`pg_dump` / `pg_restore` 加 `--no-privileges`。恢复到没有运行时账号的库时不会出错，恢复后后端重启会重新授权。
- **测试用同样的方式**：pytest 迁移后给 `boardgame_app_test` 授权，业务代码全部用受限账号跑；只有清表（TRUNCATE）用拥有者账号。CI 的完整环境冒烟也设置 `APP_DB_PASSWORD`。

## 理由
- 只有独立登录的账号，才能真正防住"拿到应用连接的人"。
- 只追加的清单只写在触发器里，授权自动推导，加新的只追加表时只写迁移，不会两处不一致。
- 全部测试都在受限账号下运行，权限不够的地方会直接暴露。例如 `SELECT … FOR UPDATE` 需要 UPDATE 权限，所以只追加的表不能加行锁。

## 代价与影响
- 环境文件多一项 `APP_DB_PASSWORD`。已有环境的启用步骤见 [deployment.md](../../handover/deployment.md) §10。
- 只追加的表不能做 `SELECT … FOR UPDATE`，也不能做 `INSERT … ON CONFLICT DO UPDATE`。要串行化时用 advisory lock，或者锁它的父表（例如锁账户、锁订单）。
- 运行时账号没有 TRUNCATE 和 DDL 权限：后端代码里不能建表、改表。需要的话写迁移。
- 注销删除积分明细依赖 `points_ledger` 保留 DELETE 权限。以后要改成匿名化时，同时把触发器改成拦 DELETE。

## 复审条件
- 拆分出独立服务，或者改用连接池代理（如 PgBouncer）时，重新评估账号划分。
- 需要在数据库层强制模块边界时（例如多团队协作），考虑每个模块一个账号，或者用行级安全（RLS）。
