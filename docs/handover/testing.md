# 测试手册

> 状态：生效 · 更新：2026-12-07 · 关联需求：M5、M6 · SPEC：§2.2、§11.3 · 切片：[S11](../slices/S11/spec.md)

本手册说明各类测试怎么跑，以及每条 MVP 验收场景（AC）由哪些自动化测试覆盖。自动化测试之外的人工验收见 [manual-tests.md](manual-tests.md)。

## 1. 一条命令跑完本机检查

```bash
make verify
```

依次执行：

| 步骤 | 内容 | 单独执行 |
|---|---|---|
| lint | ruff、ruff format、import-linter（后端模块边界）；ESLint（含"页面不能直接调用平台接口"）和 tsc；文档相对链接；CLAUDE.md、AGENTS.md 的行数；高风险切片的审查记录；AC 追溯 | `make lint` |
| test | 后端 pytest（真实 PostgreSQL）；前端 `node --test` 单元测试 | `make test` |
| API 类型 | 重新导出 OpenAPI 并生成 `packages/api-client`，与仓库里的结果比较 | `./scripts/check-api-client.sh` |
| 小程序构建 | Taro 编译微信小程序产物 | `make weapp` |

前提：已按 README「本机开发」装好依赖（`make install`），数据库容器在运行（`make dev-db`），`.env` 里 `TEST_DATABASE_URL` 指向测试库。**测试会清空测试库**，不要指向开发库或正式库。

第一次使用需要建测试库：

```bash
make compose args="exec db createdb -U boardgame boardgame_test"
```

## 2. 后端测试

```bash
make test-backend
```

- 目录：`backend/tests/<模块>/`，与 `backend/app/<模块>/` 对应；`backend/tests/core/` 是公共能力（迁移、模块边界、日志、金额与时钟、配置）。
- 每个用例的说明（docstring）写明它覆盖的切片用例编号，如 `（S4-AC-03）`，追溯脚本靠这个找到测试。
- 并发场景（如 AC-01 两人同时锁桌、AC-07 并发核销）用真实 PostgreSQL 和多个连接测试，不用模拟。
- 只跑一个模块：`cd backend && uv run pytest tests/ses -q`。

## 3. 前端测试

```bash
make test-frontend
```

- `apps/miniapp/test/`：适配层选择、埋点批量上报、平台接口违规样例（S1-AC-07）。
- `apps/admin-web/test/`、`packages/design-tokens/test/`：工具函数与设计令牌。
- `packages/store-map/test/`：门店立体地图的场景几何与缩放摆放（顾客首页、后台共用）。
- 页面交互由冒烟测试覆盖。

## 4. 冒烟测试（完整环境，浏览器端到端）

对 `make up` 启动的完整环境，用 Playwright 驱动 Chromium 走三端的主要流程（`tests/smoke/smoke.test.mjs`，目前 32 条）：

```bash
make up && make seed-up
```

```bash
pnpm --filter @boardgame/smoke install-browser
```

```bash
make smoke
```

- 默认地址 `http://localhost:$WEB_PORT`；对别的环境用 `SMOKE_BASE_URL=https://<域名> make smoke`，自签证书加 `SMOKE_IGNORE_HTTPS_ERRORS=1`。
- 冒烟会写入测试数据（开台、结账、退款、发券），**只对本机或验收环境跑**。
- 失败时看 `make logs`。

## 5. 恢复演练

```bash
make restore-drill
```

先备份一次，把备份恢复到临时库 `<库名>_restore`，核验迁移版本、表，并按备份时的清单逐表核对行数、内容和金额合计（S43），然后删除临时库；不碰正在用的库。演练指定备份：`./scripts/restore-drill.sh backups/<文件>`。`make check-restore` 在临时库里做出各种坏的恢复结果，确认都能查出来。

## 6. CI

`.github/workflows/ci.yml`，每次推送到 `main` 和每个 PR 都跑：

| Job | 内容 |
|---|---|
| 后端 | ruff、模块边界、文档链接与 AC 追溯、pytest |
| 前端 | tsc 和 ESLint、单元测试、H5 与微信小程序构建、后台构建 |
| API 类型 | 生成结果与仓库一致 |
| 完整环境 | `make up`、种子、冒烟、种子重复导入、自动备份、恢复演练 |

## 7. 验收场景追溯

`scripts/ac_trace.py` 从三处生成追溯：

1. [acceptance.md](../quality/acceptance.md) 的项目级 AC（标"MVP 之后"的不要求）；
2. 各切片 `docs/slices/<切片>/spec.md` 的用例表：每行的"覆盖 AC"，没写时继承规格开头的"覆盖 AC"；
3. 测试代码（`backend/tests`、`tests/smoke`、前端 `test/`）和 CI 配置里引用的切片用例编号（支持 `S4-AC-01~03`、`S4-AC-01、02` 写法）。

任何一条 MVP AC 没有被带自动化测试的切片用例覆盖时，脚本失败（`make lint` 和 CI 都会执行）。

```bash
python3 scripts/ac_trace.py
```

```bash
python3 scripts/ac_trace.py --markdown
```

第二条输出下表。**表格由脚本生成，测试或规格变化后重新生成并替换本节表格。** 没有自动化测试的切片用例（需要人工或真机验证的）由脚本另行列出。

| AC | 场景 | 切片用例（有自动化测试的） | 测试文件 |
|---|---|---|---|
| AC-01 | 两个店员同时锁同一张桌 | S4-AC-01、S4-AC-05、S4-AC-06、S4-AC-13 | `backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_register_bind.py` |
| AC-02 | 顾客扫描一张未锁定的桌 | S4-AC-02、S4-AC-05、S4-AC-06、S4-AC-13 | `backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_register_bind.py` |
| AC-03 | 10:00 店员给 8 人桌登记 4 人，3 人扫码绑定；10:30 第 5 人到店，店员再登记 1 人，他再扫码绑定 | S2-AC-01、S4-AC-03、S4-AC-05、S4-AC-06、S4-AC-13 | `backend/tests/iam/test_login.py`<br>`backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_register_bind.py` |
| AC-04 | 中途有新顾客到店，店员入桌登记 | S4-AC-04、S4-AC-05、S4-AC-06、S4-AC-13 | `backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_register_bind.py` |
| AC-05 | 店员为一人（或从全店选几人跨桌合并）结账 | S5a-AC-02、S5a-AC-07、S5a-AC-10、S5a-AC-12、S5a-AC-13 | `backend/tests/ses/test_checkout.py`<br>`backend/tests/txn/test_orders.py`<br>`backend/tests/txn/test_pay.py` |
| AC-06 | 店员发起结账后取消，或报价过期；填实际离开时间结账 | S5a-AC-03、S5a-AC-04、S5a-AC-05、S5a-AC-07、S5a-AC-10、S5a-AC-12、S5a-AC-13 | `backend/tests/ses/test_checkout.py`<br>`backend/tests/txn/test_orders.py`<br>`backend/tests/txn/test_pay.py` |
| AC-07 | 支付回调重放；余额并发核销 | S5a-AC-06、S5a-AC-07、S5a-AC-10、S5a-AC-12、S5a-AC-13、S5b-AC-01、S5b-AC-02、S5b-AC-03、S5b-AC-05、S5b-AC-06、S5b-AC-09、S5b-AC-10、S5b-AC-11、S5b-AC-12、S5b-AC-13、S5b-AC-14、S5b-AC-15、S5c-AC-15 | `backend/tests/mbr/test_members.py`<br>`backend/tests/mbr/test_wallet.py`<br>`backend/tests/ses/test_checkout.py`<br>`backend/tests/txn/test_orders.py`<br>`backend/tests/txn/test_pay.py`<br>`backend/tests/txn/test_refunds.py` |
| AC-08 | 会员到期，或规则换版 | S10a-AC-01、S10a-AC-02、S10a-AC-03、S10a-AC-04、S10a-AC-06、S10a-AC-07、S5a-AC-11、S5b-AC-01、S5b-AC-02、S5b-AC-03、S5b-AC-05、S5b-AC-06、S5b-AC-07、S5b-AC-08、S5b-AC-09、S5b-AC-10、S5b-AC-11、S5b-AC-13、S5b-AC-14、S5b-AC-15 | `backend/tests/mbr/test_members.py`<br>`backend/tests/mbr/test_wallet.py`<br>`backend/tests/txn/test_coupons.py`<br>`backend/tests/txn/test_orders.py`<br>`backend/tests/txn/test_promotions.py` |
| AC-09 | 本桌没有兼容基础版时登记扩展；同一盒库存同时登记到两张桌，或已租出的库存被登记在桌 | S12b-AC-01、S3-AC-01、S3-AC-02、S3-AC-03、S3-AC-04、S3-AC-05、S3-AC-06、S3-AC-07、S3-AC-08、S3-AC-09、S3-AC-10、S3-AC-11、S3-AC-12、S6-AC-01、S6-AC-02、S6-AC-03、S6-AC-04、S6-AC-05、S6-AC-07、S6-AC-08、S6-AC-09、S6-AC-10、S6-AC-11 | `backend/tests/gam/test_catalog.py`<br>`backend/tests/gam/test_copies.py`<br>`backend/tests/gam/test_import.py`<br>`backend/tests/gam/test_placements.py`<br>`backend/tests/gam/test_rentals.py`<br>`backend/tests/test_seed.py`<br>`tests/smoke/smoke.test.mjs` |
| AC-10 | 桌位链接被复制，或访问其他桌；顾客打开游玩中心 | S2-AC-02、S2-AC-03、S2-AC-04、S2-AC-05、S2-AC-06、S2-AC-07、S2-AC-08、S2-AC-09、S2-AC-10、S2-AC-11、S2-AC-12、S2-AC-13、S2-AC-14、S4-AC-05、S4-AC-06、S4-AC-13、S4-AC-14、S6-AC-01、S6-AC-02、S6-AC-05、S6-AC-07、S6-AC-08、S6-AC-09、S6-AC-10、S6-AC-11、S6-AC-12 | `backend/tests/api/test_routes.py`<br>`backend/tests/gam/test_placements.py`<br>`backend/tests/iam/test_admin_login.py`<br>`backend/tests/iam/test_profile.py`<br>`backend/tests/iam/test_staff.py`<br>`backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_register_bind.py`<br>`backend/tests/str/test_business_day.py`<br>`backend/tests/str/test_tables.py`<br>`backend/tests/test_seed.py`<br>`tests/smoke/smoke.test.mjs` |
| AC-11 | 顾客暂时离开 | S4-AC-05、S4-AC-06、S4-AC-12、S4-AC-13 | `backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_register_bind.py` |
| AC-12 | 全员结账但桌游还在桌上 | S6-AC-01、S6-AC-02、S6-AC-05、S6-AC-06、S6-AC-07、S6-AC-08、S6-AC-09、S6-AC-10、S6-AC-11 | `backend/tests/gam/test_placements.py` |
| AC-13 | RFID 串读、漏读、离线、消息重放 | MVP 之后 | — |
| AC-14 | 预约取消、超时释放、押金、重复加入拼团、拼团满员 | S7a-AC-02、S7a-AC-03、S7a-AC-04、S7a-AC-05、S7a-AC-06、S7a-AC-07、S7a-AC-08、S7a-AC-09、S7a-AC-10、S7a-AC-11、S7b-AC-01、S7b-AC-02、S7b-AC-03、S7b-AC-04、S7b-AC-05、S7b-AC-06、S7b-AC-07、S7b-AC-08 | `backend/tests/rsv/test_parties.py`<br>`backend/tests/rsv/test_reservations.py` |
| AC-14b | 等位取号与叫号 | MVP 之后 | — |
| AC-15 | 工单流转、交接班 | S8a-AC-01、S8a-AC-02、S8a-AC-03、S8a-AC-04、S8a-AC-05、S8a-AC-06、S8a-AC-07、S8a-AC-08、S8a-AC-09、S8b-AC-01、S8b-AC-02、S8b-AC-03、S8b-AC-04、S8b-AC-05、S8b-AC-06、S8b-AC-07 | `backend/tests/ops/test_checklists.py`<br>`backend/tests/ops/test_exceptions.py`<br>`backend/tests/ops/test_handovers.py`<br>`backend/tests/ops/test_notifications.py`<br>`backend/tests/ops/test_registrations.py`<br>`backend/tests/ops/test_tickets.py`<br>`backend/tests/ops/test_work.py` |
| AC-16 | 多渠道收款、退款、对账 | S5c-AC-01、S5c-AC-02、S5c-AC-03、S5c-AC-04、S5c-AC-05、S5c-AC-06、S5c-AC-07、S5c-AC-08、S5c-AC-09、S5c-AC-10、S5c-AC-11、S5c-AC-12、S5c-AC-13、S5c-AC-14、S5d-AC-01、S5d-AC-02、S5d-AC-03、S5d-AC-04、S5d-AC-05、S5d-AC-06、S5d-AC-07、S5d-AC-08、S5d-AC-09、S5d-AC-10、S5d-AC-11、S5d-AC-12、S5d-AC-13 | `backend/tests/txn/test_catalog.py`<br>`backend/tests/txn/test_finance.py`<br>`backend/tests/txn/test_refunds.py` |
| AC-17 | 数据缺失或重复；用户自报战绩 | S9a-AC-01、S9a-AC-02、S9a-AC-03、S9a-AC-04、S9a-AC-05、S9a-AC-06、S9a-AC-07、S9a-AC-08、S9a-AC-09、S9c-AC-01、S9c-AC-02、S9c-AC-03、S9c-AC-04、S9c-AC-05、S9c-AC-06 | `.github/workflows/ci.yml`<br>`backend/tests/dat/test_overview.py`<br>`backend/tests/dat/test_quality.py`<br>`backend/tests/dat/test_tracking.py` |
| AC-18 | 备份恢复、设备重连 | S1-AC-01、S1-AC-02、S1-AC-03、S1-AC-04、S1-AC-05、S1-AC-06、S1-AC-07、S1-AC-08、S1-AC-09、S1-AC-10、S1-AC-11、S1-AC-12、S1-AC-13、S1-AC-14、S9c-AC-01、S9c-AC-02、S9c-AC-03、S9c-AC-04、S9c-AC-05、S9c-AC-06 | `.github/workflows/ci.yml`<br>`apps/miniapp/test/platform-rule.test.mjs`<br>`backend/tests/core/test_logging.py`<br>`backend/tests/core/test_migrations.py`<br>`backend/tests/core/test_module_boundaries.py`<br>`backend/tests/core/test_money_clock.py`<br>`backend/tests/dat/test_quality.py`<br>`backend/tests/plt/test_health_auth.py`<br>`backend/tests/plt/test_idempotency.py`<br>`backend/tests/plt/test_outbox.py`<br>`backend/tests/plt/test_scheduler.py`<br>`backend/tests/test_seed.py`<br>`tests/smoke/smoke.test.mjs` |
| AC-19 | 全员结账 | S4-AC-05、S4-AC-06、S4-AC-11、S4-AC-13、S5a-AC-02、S5a-AC-07、S5a-AC-10、S5a-AC-12、S5a-AC-13 | `backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_checkout.py`<br>`backend/tests/ses/test_moves.py`<br>`backend/tests/ses/test_operations.py`<br>`backend/tests/ses/test_register_bind.py`<br>`backend/tests/txn/test_orders.py`<br>`backend/tests/txn/test_pay.py` |
| AC-20 | 租借：租出、到期提醒、逾期、归还验收（缺件） | （MVP 之后）S12b-AC-01、S12b-AC-02、S12b-AC-03、S12b-AC-04、S12b-AC-05、S12b-AC-06、S12b-AC-07、S12b-AC-08 | `backend/tests/gam/test_rentals.py` |
| AC-21 | 换桌、合桌、拆桌（在可视化桌况上拖动玩家） | S4-AC-05、S4-AC-06、S4-AC-10、S4-AC-13 | `backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_moves.py`<br>`backend/tests/ses/test_register_bind.py` |
| AC-22 | 顾客未结账离店 | S5a-AC-07、S5a-AC-08、S5a-AC-09、S5a-AC-10、S5a-AC-12、S5a-AC-13 | `backend/tests/ses/test_checkout.py`<br>`backend/tests/txn/test_orders.py`<br>`backend/tests/txn/test_pay.py` |
| AC-23 | 店员登记错人数；顾客远程扫码绑错玩家 | S4-AC-05、S4-AC-06、S4-AC-07、S4-AC-08、S4-AC-13 | `backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_operations.py`<br>`backend/tests/ses/test_register_bind.py` |
| AC-24 | 店员修正玩家开始时间；店员调换两个玩家的绑定 | S4-AC-05、S4-AC-06、S4-AC-07、S4-AC-09、S4-AC-13 | `backend/tests/ses/test_api.py`<br>`backend/tests/ses/test_operations.py`<br>`backend/tests/ses/test_register_bind.py` |
| AC-25 | 计费：不满起步、跨封顶、营业结束后的加班、换到不同桌型、跨午夜 | S5a-AC-01 | `backend/tests/txn/test_pricing.py` |
| AC-26 | 多种优惠同时适用（会员、限时折扣、优惠券、套餐、新客、储值折扣） | S10a-AC-04、S10a-AC-05、S5b-AC-04 | `backend/tests/mbr/test_members.py`<br>`backend/tests/txn/test_coupons.py`<br>`backend/tests/txn/test_promotions.py` |
| AC-27 | 有欠款的用户绑定玩家、创建预约、加入拼团 | S7a-AC-01、S7a-AC-02、S7a-AC-03、S7a-AC-04、S7a-AC-05、S7a-AC-06、S7a-AC-07、S7a-AC-08、S7a-AC-09、S7a-AC-10、S7a-AC-11、S7b-AC-01、S7b-AC-02、S7b-AC-03、S7b-AC-04、S7b-AC-05、S7b-AC-06、S7b-AC-07、S7b-AC-08 | `backend/tests/rsv/test_parties.py`<br>`backend/tests/rsv/test_reservations.py` |
| AC-28 | 顾客注销账号 | S9b-AC-01、S9b-AC-02、S9b-AC-03、S9b-AC-04、S9b-AC-05、S9b-AC-06、S9b-AC-07 | `backend/tests/dat/test_personal.py` |
| AC-29 | 店长日报与顾客个人数据 | S9b-AC-01、S9b-AC-02、S9b-AC-03、S9b-AC-04、S9b-AC-05、S9b-AC-06、S9b-AC-07 | `backend/tests/dat/test_personal.py` |
