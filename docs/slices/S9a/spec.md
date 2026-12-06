# S9a 店铺状况、指标字典与埋点 — 规格（spec）

> 状态：**已冻结 v1（Agent 自助推进编写，自审通过，待用户复核）** · 更新：2026-12-06
> 需求 ID：DAT-02（前端行为埋点）、DAT-04（指标字典及其版本管理）、DAT-07（店铺状况总览、营业日报） · 覆盖 AC：AC-17（质量标记的覆盖率部分）
> 依赖切片：S4~S8b（玩家、在桌、收入日报、工单、异常） · 规则来源：[metrics.md](../../data/metrics.md) §2~§5、§7，[tracking.md](../../data/tracking.md)，[privacy.md](../../domain/privacy.md) §2、§4

## 1. 目标

- 新建 DAT 模块。DAT 不写别的模块的表，所有业务数字都通过对方 `service` 的只读统计接口取，**实时计算**，口径以 metrics.md 为准。
- 指标字典（DAT-04）：每个指标有编号、名称、口径说明、单位、来源层、版本。报表接口返回的每个数字都带指标编号，后台可以查字典。
- 店铺状况（M-01，DAT-07）：实时区块 + 任选营业日或区间的营收与收款、客流与桌位、桌游三块，和上一个等长周期对比；同时给出覆盖率和修正率。
- 埋点（DAT-02）：小程序和后台通过适配层批量上报前端行为，后端校验后写入 `dat.analytics_event`，按营业日汇总，原始记录 13 个月后清理。

## 2. 非目标

- 顾客个人数据 C-14、月度和年度报告（DAT-11）、数据质量页 M-11（DAT-05）、导出与备份恢复（DAT-06）：S9b。
- 运营类报表（metrics §6：工单时长、预约到店率等）、漏斗报表（tracking §4）：DAT-08，S13。本切片只提供埋点按事件计数。
- `daily_metric` 预计算表：MVP 数据量小，全部实时计算；以后变慢再加（不改接口）。
- `business_event` 副本表：领域事件已经长期保存在 PLT outbox，S9a 不复制。
- 桌位停用的历史区间：可营业时长按**当前**启用的桌位计（STR 没有停用历史，记 open-questions）。

## 3. 指标字典（DAT-04）

- 表 `dat.metric_definition`：`(code, version)` 唯一；名称、分类（REVENUE / TRAFFIC / GAMES / LIVE / QUALITY）、单位（FEN / COUNT / RATIO / MINUTES / HOURS）、口径说明、来源层（metrics §1 的类别，可多个）、生效日期。
- 字典内容写在代码常量 `app/dat/metrics.py`，种子（部署和升级时执行 `python -m seeds`）调 `ensure_definitions` **只补缺失的 (code, version)**，不改已有行。口径变了：改 metrics.md → 常量里该指标 `version + 1` → 新增一行；旧版本保留。
- 每个指标只认当前版本（最大 version）；报表数字带 `metric` 编号，前端从字典取名称和说明（悬停显示）。
- 测试保证：店铺状况接口里出现的每个指标编号都在字典里。
- 接口 `GET /dat/metrics`（`dat.report.view`）。后台 M-02 加"指标字典"页签。

## 4. 店铺状况（DAT-07，M-01）

权限：`dat.report.view`。区间按营业日，最长 62 天（与收入日报一致）；默认今天。

### 4.1 实时 `GET /dat/overview/live`

- 桌况：每张桌（编号、状态、计费中人数、容量），按状态计数（空闲 / 使用中 / 结账中 / 维修）。
- 当前计费中的玩家数、待领取和处理中工单数、打开的异常数、待归位盒数。
- 后台每 30 秒刷新。

### 4.2 区间 `GET /dat/overview?start&end`

返回本期和上一个等长周期（`prev_start ~ prev_end`）两份同结构数据，前端显示变化百分比。

**营收与收款**：直接用 TXN 收入日报的合计（`reports.daily`），不重算：经营收入及构成、按渠道收款、储值充值（本金、赠送）、优惠、退款、新增欠款、售卡收款；另给当前欠款余额、储值余额。

**客流与桌位**（metrics §2、§4）：

| 指标 | 口径（实现） |
|---|---|
| 人次 `visits` | 营业日在区间内、状态不是 REMOVED 的玩家数 |
| 顾客数 `customers` | 这些玩家**绑定过**的不同用户数（按玩家时间线的 BOUND 记录，解绑后仍算） |
| 绑定率 `bind_rate` | 绑定过用户的玩家 ÷ 人次（同时是"顾客数"的覆盖率） |
| 新客 `new_customers` | 顾客中，第一次绑定玩家的营业日落在区间内的人数 |
| 会员占比 `member_share` | 结账时有会员权益核销的玩家 ÷ 绑定过的玩家 |
| 玩家时长 | 开始 → 计费截止（`billing_end_at`）；还在计时的算到"现在"并计入 `provisional_seats` |
| 平均 / 中位停留 `stay_avg_minutes` / `stay_median_minutes` | 玩家时长的平均值、中位数 |
| 桌位利用率 `table_util` | 各桌位会话锁定时段与每天营业时段的交集之和 ÷ 可营业时长 |
| 座位利用率 `seat_util` | 玩家时段与营业时段的交集之和 ÷ Σ(桌位容量 × 营业时长)；可能超过 100% |
| 平均同时人数 `avg_concurrent` | 玩家时长之和 ÷ 桌位会话时长之和（不截营业时段） |
| 可营业时长 | 每个营业日的营业时段（STR 营业时间；不营业的日子为 0）× 当前启用的桌位数 |
| 在店人数曲线 `curve` | 只在区间是单个营业日时给：营业时段内（不营业则整个营业日）每 15 分钟一个点，取该时刻计费中的玩家数，只画到当前时刻；多日区间给每天的人次 |

- 人次、顾客、停留时长按玩家的**营业日**归属；桌位 / 座位利用率、平均同时人数、曲线按**计时时段与区间时间窗的交集**算，所以前一个营业日开始、一直计时到今天的玩家计入今天的占用，但不算今天的人次。

**桌游**（metrics §5）：

| 指标 | 口径 |
|---|---|
| 在桌次数 `placements` | 开始时间（`placed_at`）落在区间时间窗内的在桌记录数 |
| 热门桌游前 10 `top_titles` | 按作品汇总在桌次数，带在桌时长（小时） |
| 未上桌桌游 `idle_copies` | 当前可用的库存里，截至区间结束最近 N 天（7 / 30 / 90，默认 30）没有在桌记录的；给数量和前 50 条（编号 · 作品名） |
| 桌游周转率 `turnover` | 在桌次数 ÷ 当前可用库存数 |
| 平均归位时长 `reshelve_avg_minutes` | 区间内完成的归位工单：完成 − 创建（归位工单在桌游变为待归位时创建，S8a） |

**质量**（metrics §6 统计约束；AC-17 的覆盖率部分）：

| 指标 | 口径 |
|---|---|
| 修正率 `correction_rate` | 有"修正开始时间"记录的玩家 ÷ 人次 |
| 计时未结束 `provisional_seats` | 区间内仍在计时的玩家数（时长按现在计，数字会变） |
| 在桌记录覆盖率 `placement_coverage` | 有至少一条在桌记录的桌位会话 ÷ 桌位会话数 |

- 缺失不等于 0：分母为 0 时比率返回 `null`，前端显示"—"。
- 所有数字由后端计算；前端只展示、算变化百分比。

## 5. 埋点（DAT-02）

### 5.1 上报 `POST /dat/track`

- 登录可选：带 token 时服务端填 `user_id`（店员同样填自己的 user_id）；不带则为空。不需要幂等键：每条事件带客户端生成的 `id`（UUID），重复的直接忽略。
- 请求 `{events: [...]}`，最多 50 条；字段见 tracking.md §2：`id, event_name, occurred_at, client_id(≤64), app, page_id(≤16), entry, props, app_version(≤32)`。
- 校验（不通过的那条丢弃，其余照收，返回 `{accepted, dropped}`）：
  - `event_name` 必须在 tracking.md §3 清单里；`app`、`entry` 必须是规定的值。
  - `props` 最多 8 个键，键名 `[a-z_]{1,32}`，值只能是长度 ≤64 的字符串、数字、布尔；键名禁止 `nickname / name / phone / mobile / avatar / text / q / note / openid`（个人资料和自由文本）。
  - `occurred_at` 与服务端时间相差超过 7 天的，改用服务端接收时间，并在 `clock_skewed` 标记。
- 服务端记 `received_at`、`business_day`（按接收时刻）。日志只记条数。

### 5.2 汇总与清理

- 定时任务 `dat.analytics.rollup`（每小时）：把**已结束营业日**的原始事件汇总到 `dat.analytics_daily`（营业日, app, event_name, page_id → 次数、不同 client 数），按 (营业日, app, event_name, page_id) 唯一，重复执行覆盖为最新结果。
- 定时任务 `dat.analytics.purge`（每天）：删除早于 `dat.settings.analytics_retention_months`（默认 13）个月的原始事件；只删已汇总过的营业日。
- 查询 `GET /dat/analytics?start&end`（`dat.report.view`）：按事件、页面汇总的次数和 client 数（已结束的营业日读汇总表，今天读原始表）。后台 M-02 加"埋点"页签。

### 5.3 前端

- 小程序 `adapters/track`：mock 和 weapp 共用同一个批量上报器——攒到 20 条或 10 秒发一次；失败存本地（最多 200 条，超出丢最早的），下次启动或下次上报时重发；`client_id` 首次随机生成存本地。mock 模式同时输出到控制台。
- `hooks/usePageView(pageId, props?)`：页面显示时发 `page_view`；所有顾客和店员页面接入。
- 接入的行为事件：`scan_open`（/t、/g、/p 入口）、`bind_confirm_click`、`order_pay_click`、`game_search`（只记筛选条件和结果数）、`game_detail_view`、`wishlist_toggle`（C-03"想玩"）、`placement_start`、`service_call_click`、`reservation_start`、`party_join_click`、`membership_view`、`topup_view`、`staff_action`（开台、登记玩家、发起结账、领取工单、交班）。`coupon_select`、`report_share` 等对应页面出现时再接（S9b、S10）。
- 后台：路由变化时发 `page_view`（page_id = 菜单编号 M-xx），走同一个上报接口。

## 6. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/dat/metrics` | `dat.report.view` | 指标字典（当前版本 + 历史版本） |
| GET | `/dat/overview/live` | `dat.report.view` | §4.1 |
| GET | `/dat/overview?start&end&idle_days` | `dat.report.view` | §4.2 |
| POST | `/dat/track` | 可选登录 | §5.1 |
| GET | `/dat/analytics?start&end` | `dat.report.view` | §5.2 |

其他模块新增的只读统计接口（只返回 DAT 需要的字段，不含个人资料）：

- SES `stat_seats(start, end)`：区间营业日内的玩家（ID、桌位会话、营业日、开始、计费截止、状态、绑定过的用户 ID 列表、是否修正过开始时间）；`stat_table_sessions(t0, t1)`：与时间窗相交的桌位会话（ID、桌、锁定、释放）；`first_bound_days(user_ids)`：每个用户第一次绑定的营业日。
- GAM `stat_placements(t0, t1)`：在桌记录（库存、作品、桌位会话、开始、结束）；`available_copies()`：当前可用库存（ID、编号、作品）；`last_placed_at(copy_ids)`。
- MBR `redeemed_seat_ids(seat_ids)`：有会员权益核销的玩家。
- OPS `live_counts()`：待领取、处理中工单数、打开的异常数；`reshelve_minutes(t0, t1)`：区间内完成的归位工单时长列表。
- STR 已有 `list_tables`、`business_hours_on`、`day_bounds`；TXN 已有 `reports.daily`（对外导出）；SES 已有 `board`；GAM 已有 `to_reshelve_count`。

## 7. 数据

- `dat.metric_definition`、`dat.analytics_event`（id 主键 = 客户端 UUID；索引 (business_day)、(received_at)）、`dat.analytics_daily`。迁移 0022。
- 配置 `dat.settings`：`analytics_retention_months`（13）。

## 8. 界面

- **M-01 店铺状况**：顶部实时卡片（计费中人数、工单、异常、待归位）+ 桌况小格子；日期区间（默认今天，快捷：今天 / 昨天 / 近 7 天 / 近 30 天）；三个区块的指标卡（本期、上期、变化）；单日显示在店人数曲线（SVG 折线），多日显示每日人次柱；热门桌游表、未上桌桌游表；质量提示一行。指标名悬停显示字典口径。
- **M-02 运营分析**：现有"登记"之外加"埋点""指标字典"两个页签。

## 9. 验收用例

| ID | 场景 | 预期 |
|---|---|---|
| S9a-AC-01 | 启动两次 `ensure_definitions`；店铺状况返回的指标编号 | 字典不重复；每个编号都在字典里 |
| S9a-AC-02 | 构造一天：3 位玩家（1 位访客、1 位解绑过、1 位移除）、1 位修正开始时间、1 位还在计时 | 人次、顾客数、绑定率、修正率、计时未结束、平均 / 中位停留按 §4.2 口径算对；移除的不计 |
| S9a-AC-03 | 营业 10:00~22:00、2 张桌；一桌锁 2 小时坐 3 人 | 桌位利用率 = 2/24，座位利用率按容量算，平均同时人数 = 3；单日曲线在锁定时段为 3 |
| S9a-AC-04 | 新客：用户上个月绑定过、本区间又来 | 不算新客；第一次来的算 |
| S9a-AC-05 | 会员占比、营收块 | 有核销的玩家计入；营收数字与 `/txn/reports/daily` 合计一致，充值不算收入 |
| S9a-AC-06 | 桌游：两款作品在桌 3 次 / 1 次；一盒 30 天没上桌；归位工单 | 热门排序、未上桌列表、周转率、平均归位时长正确 |
| S9a-AC-07 | 区间对比、区间超过 62 天、没有 `dat.report.view` 的店员 | 返回上期数据；400；403 |
| S9a-AC-08 | 埋点：同一批含重复 id、未知事件、带 `phone` 的 props、时间偏差 10 天 | 重复的只存一条；未知和违规的丢弃并计入 dropped；偏差的用接收时间并标记 |
| S9a-AC-09 | 汇总与清理 | 汇总重跑结果不变；超过保留期且已汇总的原始事件被删，未汇总的不删 |
