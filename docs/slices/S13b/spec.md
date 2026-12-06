# S13b 会员分群与自动化运营 — 规格（spec）

> 状态：**已冻结 v1（自审通过，待用户复核）** · 更新：2026-12-07
> 需求 ID：MBR-10（会员生命周期管理、RFM 分群）、MBR-09（权益规则引擎：可配置的自动化运营） · 覆盖 AC：无（MVP 之后；路线表出口"指标都能追溯到事件"）
> 依赖切片：S4（座位绑定）、S5b（会员卡）、S5c（支付）、S10a（优惠券）、S8a（通知端口） · 规则来源：[membership-rules.md](../../domain/membership-rules.md)、[metrics.md](../../data/metrics.md)
> 阈值、分组、触发方式都是可配置占位（◐），默认值登记在 open-questions 107 起。

## 1. 目标

- 店长在后台 M-07「用户与会员」看到每位顾客所处的生命周期阶段和 RFM 分数，按阶段 / 分组筛出名单。
- 店长配置自动化规则："顾客进入某个阶段时，自动发某张券、发一条消息"，系统按天执行、不重复、留记录。

## 2. 范围

- 做：顾客画像快照（每个营业日刷新一次，可手动刷新）、阶段与 RFM、分组、名单；自动化规则、执行记录；设置页。
- 不做：顾客自己看到分群结果；按任意条件组合的人群圈选；短信、公众号等新通道（只用现有通知端口）；一次性对当前人群群发（只在"进入阶段"时触发）。

## 3. 顾客画像（MBR-10）

### 3.1 数据来源（只调用其他模块的 service）

| 字段 | 来源 | 口径 |
|---|---|---|
| 首次 / 最近到店营业日 | SES `visit_summary` | 被绑定到座位（未被移除）的营业日 |
| 区间内到店天数（F） | SES 同上 | 最近 `window_days` 天内不同营业日数 |
| 区间内消费（M） | TXN `spend_by_user` | 最近 `window_days` 天内本人付款的已确认支付合计（分），不含储值充值、预约押金、租借押金；退款不扣减 |
| 是否会员 | MBR 自己的会员卡 | 今天有有效会员卡 |
| 用户列表 | IAM `active_user_ids` | 未注销的用户（含没到过店的） |

### 3.2 生命周期阶段

按顺序判断（今天 = 当前营业日）：

1. 没有到店记录 → **NEVER 未到店**
2. 首次到店在最近 `new_days`（30）天内 → **NEW 新客**
3. 最近到店在最近 `active_days`（30）天内 → **ACTIVE 活跃**
4. 最近到店在最近 `lost_days`（90）天内 → **DORMANT 沉睡**
5. 其余 → **LOST 流失**

### 3.3 RFM 分数（1~3）

- R：距最近到店天数 ≤ `r_days[0]`（14）为 3，≤ `r_days[1]`（45）为 2，否则 1；没到过店为 0。
- F：区间内到店天数 ≥ `f_days[0]`（6）为 3，≥ `f_days[1]`（2）为 2，≥ 1 为 1，否则 0。
- M：区间内消费 ≥ `m_fen[0]`（500 元）为 3，≥ `m_fen[1]`（100 元）为 2，> 0 为 1，否则 0。

### 3.4 分组（按顺序取第一个符合的）

| 分组 | 条件 |
|---|---|
| VALUE 重要价值 | R = 3 且 F ≥ 2 且 M = 3 |
| RETAIN 重要挽留 | R = 1 且 F ≥ 2 且 M ≥ 2 |
| POTENTIAL 潜力 | R = 3 且 F ≤ 1 |
| GENERAL 一般 | 其余到过店的 |
| NONE 未到店 | 没到过店 |

### 3.5 快照与刷新

- 快照表 `mbr.customer_profile` 每人一行，记阶段、进入该阶段的营业日（`stage_since`）、分数、分组、是否会员、刷新时间。
- 定时任务每小时检查：当前营业日还没刷新过就整店刷新一次；店长也可以手动刷新（`mbr.segment.manage`）。
- 刷新时阶段变了，`stage_since` 改成今天，并触发 §4 的自动化；阶段没变保持原值。
- 门店**第一次**刷新只建基线，不触发任何自动化（避免上线当天对所有老顾客发券）。
- 第一次刷新之后新出现的用户：上次没有快照的视为从"无"进入当前阶段，会触发。
- 设置改动（阈值）在下次刷新时生效，因此导致的阶段变化同样会触发。

## 4. 自动化运营（MBR-09）

### 4.1 规则

| 字段 | 说明 |
|---|---|
| 名称 | ≤ 32 字 |
| 进入阶段 | NEVER / NEW / ACTIVE / DORMANT / LOST 之一（必填） |
| 会员条件 | 全部 / 只会员 / 只非会员 |
| 最低 M 分 | 0~3，默认 0（不限） |
| 发券 | 券模板（可空）；执行时模板必须启用 |
| 消息 | ≤ 60 字（可空）；经通知端口发模板 `MBR_AUTOMATION`，内容为这段文字 |
| 冷却天数 | 同一规则对同一顾客至少间隔多少天（1~365，默认 90） |
| 启用 | 停用后不再执行；不删除 |

- 发券和消息至少有一个。新规则只对之后进入阶段的顾客生效，不补发。
- 消息由店长填写，不能包含顾客资料（不提供占位符）。

### 4.2 执行

- 刷新中检测到顾客进入某阶段 → 找出启用、阶段匹配、会员条件和 M 分符合的规则 → 冷却期内执行过的跳过 → 逐条执行：发券（TXN 以系统身份发 1 张，原因"自动化：<规则名>"）、发消息。
- 每次执行写一条 `mbr.automation_run`：规则、顾客、阶段、营业日、结果（DONE / SKIPPED）、券 ID、是否发了消息、跳过原因（模板已停用等）。唯一 (rule_id, user_id, run_day)，同一天重复刷新不重复执行。
- 发券或消息失败不影响刷新本身：该条记 SKIPPED 并带原因。

## 5. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/mbr/segments/summary` | `mbr.segment.view` | 各阶段、分组人数，R×F 分布，最近刷新时间 |
| GET | `/mbr/segments/users?stage=&group=&member=&limit=` | `mbr.segment.view` | 名单（编号、昵称、阶段、进入日、最近到店、到店天数、消费、R/F/M、分组、会员），最多 500 |
| POST | `/mbr/segments/refresh` | `mbr.segment.manage` | 立即刷新，返回汇总和本次触发数 |
| GET / PUT | `/mbr/segment-settings` | 看 `mbr.segment.view`，改 `mbr.segment.manage` | 阈值（配置 `mbr.segments`） |
| GET · POST · PUT `/{id}` | `/mbr/automation-rules` | 看 `mbr.segment.view`，改 `mbr.segment.manage` | 规则 |
| GET | `/mbr/automation-runs?rule_id=&limit=` | `mbr.segment.view` | 执行记录（最近 200 条） |

写接口要幂等键；版本冲突 409 `MBR_VERSION_CONFLICT`；券模板不存在 404。

## 6. 数据

- `mbr.customer_profile`：user_id(PK), store_id, stage, stage_since, first_visit_day, last_visit_day, visit_days, spend_fen, r, f, m, segment, is_member, refreshed_at；索引 (store_id, stage)。
- `mbr.segment_refresh`：store_id(PK), business_day, refreshed_at, users, triggered。
- `mbr.automation_rule`：id, store_id, name, stage, member_filter, min_m, coupon_template_id, message, cooldown_days, active, created_at, version。
- `mbr.automation_run`：id, store_id, rule_id(FK), user_id, stage, run_day, status, coupon_id, notified, reason, created_at；唯一 (rule_id, user_id, run_day)；索引 (rule_id, user_id, run_day)。
- 配置 `mbr.segments`：window_days、new_days、active_days、lost_days、r_days、f_days、m_fen。
- 权限点 `mbr.segment.view`、`mbr.segment.manage`（店长默认有，店员没有）。
- `USER_DELETED`：删除该用户的画像和执行记录。
- 迁移 0036。

## 7. 验收用例

| ID | 用例 | 期望 | AC |
|---|---|---|---|
| S13b-AC-01 | 五类顾客（没到过店、首次到店在 30 天内、最近到店 10 天前的老顾客、60 天前、120 天前）刷新 | 阶段依次为 NEVER / NEW / ACTIVE / DORMANT / LOST；改阈值后再刷新阶段随之变化 | — |
| S13b-AC-02 | 到店天数、消费（含充值、押金、普通结账）、会员卡 | R/F/M 分数、分组、是否会员正确；充值和押金不算消费 | — |
| S13b-AC-03 | 第一次刷新；之后顾客阶段变化再刷新；同一天再刷新；冷却期内再次进入 | 第一次不触发；变化时触发一次；同一天不重复；冷却期内跳过 | — |
| S13b-AC-04 | 规则发券 + 消息；只会员 / 只非会员；最低 M 分；券模板停用 | 顾客收到券（TXN 有发券记录和审计）、通知发出；条件不符的不执行；模板停用记 SKIPPED | — |
| S13b-AC-05 | 店员访问规则写接口；没有发券也没有消息；店员（没有 `mbr.segment.view`）看名单 | 403；422；403 | — |
| S13b-AC-06 | 顾客注销 | 画像和执行记录删除，名单里不再出现 | — |

## 8. 隐私与审计

- 画像只放统计数字，不复制昵称、手机号；名单展示时实时从 IAM 取编号和昵称（手机号不显示）。
- 规则、设置的修改和手动刷新写审计；自动发券沿用 TXN 发券审计（操作人为系统）。
- 顾客看不到自己的分群。
