# S12a 等位 — 规格（spec）

> **已撤销（2026-12-07）**：实现并上线后用户决定不需要等位（"用不上这个功能"）。代码、页面、设置已全部删除，迁移 0030 删除等位号表；本文件只作记录。

> 状态：**已冻结 v1（自审通过，待用户复核）** · 更新：2026-12-07
> 需求 ID：RSV-11（等位取号：满桌时排队，有空桌时通知） · 覆盖 AC：无（已撤销）
> 依赖切片：S7a（RSV 模块、`rsv.settings`）、S8a（店员站内通知、实时信号）、S10b（首页桌况） · 规则来源：[state-machines.md](../../domain/state-machines.md) §11，[privacy.md](../../domain/privacy.md)，[information-architecture.md](../../ui/information-architecture.md) §5（MVP 之后的页面）
> S12 拆成两片：S12a 等位（本切片）、S12b 租借（GAM-13、TXN-11、AC-20）。

## 1. 目标

- 顾客在首页（C-01）看到当前等位组数，取号（填人数），看到自己的号码、前面还有几组，可以取消。
- 店员在 S-10 新分页"等位"看到当天的队列：代客取号（电话、现场没有手机的顾客）、叫号、入座、过号、取消。
- 叫号后通知顾客（订阅消息，经 PLT 通知端口）；叫号超过时限没到 → 自动过号。
- 有桌位释放、且还有人在等时，提醒全体店员（站内通知）。
- 号码当天有效：营业日结束仍没处理的号自动过号。

## 2. 非目标

- 按人数自动分配桌位、自动叫号（由店员判断哪张桌适合哪一组）。
- 入座与入桌登记（S-02）关联：入座只是改等位状态，开台照常走 S-02。
- 预计等待时间（没有可靠的数据来源，首页也不显示，见 open-questions 79）。
- 未满足需求自动登记（过号、取消不写 OPS 的未满足需求）。

## 3. 状态（state-machines §11，本切片细化）

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | WAITING 等待中 | 顾客取号；店员代客取号 | `WAITLIST_TAKEN` |
| WAITING | CALLED 已叫号 | 店员叫号（`rsv.manage`），叫号截止 = 现在 + `waitlist_call_minutes` | `WAITLIST_CALLED` |
| CALLED | CALLED | 店员再次叫号：截止时间重新计算 | `WAITLIST_CALLED` |
| WAITING / CALLED | SEATED 已入座 | 店员标记入座 | `WAITLIST_SEATED` |
| CALLED | EXPIRED 已过号 | 叫号截止仍未入座（系统，原因 `TIMEOUT`）；店员过号（原因 `SKIPPED`） | `WAITLIST_EXPIRED` |
| WAITING / CALLED | EXPIRED | 所属营业日已结束（系统，原因 `DAY_END`） | `WAITLIST_EXPIRED` |
| WAITING / CALLED | CANCELLED 已取消 | 顾客取消（`USER`）；店员取消（`STAFF`，填原因）；顾客注销（`USER_DELETED`） | `WAITLIST_CANCELLED` |

- SEATED、EXPIRED、CANCELLED 是终态。过号后想继续等，重新取号（排到队尾）。

## 4. 行为

### 4.1 取号

- 前提：`waitlist_enabled` 为真，现在在今天的营业时间内（`RSV_WAITLIST_CLOSED`）。不要求满桌：是否有合适的空桌由顾客和店员判断（首页同时显示空桌数）。
- 人数 1 ~ `max_party_size`（沿用预约人数上限）。
- 顾客：每人同时只能有一个等待中或已叫号的号（部分唯一索引，`RSV_WAITLIST_ALREADY`）；有欠款拒绝 `RSV_DEBT_OUTSTANDING`（AC-27）。
- 店员代客取号（`rsv.manage`）：人数 + 简短备注（≤ 32 字，例如"窗边两位"；提示不要写手机号、姓名），不关联顾客，不检查欠款。
- 号码：本门店本营业日从 1 开始递增（`(store_id, business_day, number)` 唯一，取号时用 advisory 锁串行分配）。

### 4.2 顾客查看

- 首页卡片：`等位 N 组`（WAITING + CALLED 的数量，不含任何个人信息）；没有号时显示"取号"，有号时显示号码、状态、前面还有几组（号码比自己小的 WAITING / CALLED 数）；已叫号时醒目提示"请到前台"和截止时间。
- 顾客可以取消自己的号（WAITING / CALLED）。
- 页面显示时每 15 秒刷新一次（顾客端没有实时信号）。

### 4.3 店员（S-10 "等位"分页）

- 今天的队列：等待中、已叫号在上（按号码），已结束的在下（最多显示最近 50 条）。每行：号码、人数、来源（顾客 / 代取）、备注、取号时间、等了多久、叫号截止。顾客取号的只显示会员编号（不显示昵称、手机号）。
- 操作：叫号 / 再次叫号、入座、过号（只限已叫号）、取消（填原因）。
- 实时信号 `waitlist`：任何等位事件后刷新店员端。

### 4.4 通知

- 叫号（`WAITLIST_CALLED`）：通知顾客本人（模板 `WAITLIST_CALLED`：号码、截止时间）；代客取号的没有通知对象，由店员口头叫号。
- 系统或店员过号、店员取消：通知顾客本人（模板 `WAITLIST_ENDED`：号码、结果）。
- 桌位释放（`TABLE_RELEASED`）时还有 WAITING 的号：店员站内通知 `WAITLIST_TABLE_FREE`"有空桌：等位 N 组"（不发群机器人）。

### 4.5 定时任务（`rsv.waitlist.sweep`，每分钟）

- CALLED 且叫号截止已过 → EXPIRED（`TIMEOUT`）。
- 营业日早于今天的 WAITING / CALLED → EXPIRED（`DAY_END`）。

### 4.6 设置（`rsv.settings` 增加字段）

| 键 | 默认 | 说明 |
|---|---|---|
| `waitlist_enabled` | true | 是否开放顾客取号（关闭后店员仍可代客取号） |
| `waitlist_call_minutes` | 10 | 叫号后多少分钟内要到前台，超时自动过号（1~120） |

## 5. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/rsv/waitlist/summary` | 不需登录 | `{enabled, waiting}`（首页用） |
| POST | `/rsv/waitlist` | 登录 | 顾客取号 `{party_size}`（幂等） |
| GET | `/rsv/me/waitlist` | 登录 | 我的当前号（没有返回 null），含前面组数 |
| POST | `/rsv/waitlist/{id}/cancel` | 本人或 `rsv.manage` | 取消（店员必填原因） |
| GET | `/rsv/staff/waitlist` | `rsv.manage` | 今天的队列 |
| POST | `/rsv/staff/waitlist` | `rsv.manage` | 代客取号 `{party_size, note}` |
| POST | `/rsv/waitlist/{id}/call` · `/seat` · `/skip` | `rsv.manage` | 叫号、入座、过号 |

写接口都要幂等键；状态不对返回 409 `RSV_WAITLIST_STATE`。

## 6. 数据

- `rsv.waitlist_ticket`：id, store_id, business_day, number, user_id（可空）, party_size, note, status, called_at, call_deadline_at, ended_at, end_reason, created_by（代取的员工 ID）, created_at, version。
  - 唯一 (store_id, business_day, number)；部分唯一 (user_id) WHERE status IN (WAITING, CALLED)；索引 (store_id, business_day, status)。
  - CHECK status 取值、party_size ≥ 1、end_reason 取值（TIMEOUT / SKIPPED / DAY_END / USER / STAFF / USER_DELETED / SEATED）。
- 迁移 0029 `rsv_waitlist`。

## 7. 验收用例

| ID | 用例 | 期望 |
|---|---|---|
| S12a-AC-01 | 顾客取号；重复取号；有欠款取号；关闭等位或不在营业时间取号 | 号码递增、WAITING；409；409；409 |
| S12a-AC-02 | 两人并发取号 | 号码不重复 |
| S12a-AC-03 | 前面组数：前面有人取消、入座、过号后 | 只数号码更小的 WAITING / CALLED |
| S12a-AC-04 | 叫号 → 顾客收到通知；叫号超时 | CALLED；定时任务后 EXPIRED（TIMEOUT），顾客收到结束通知 |
| S12a-AC-05 | 入座、过号、取消的状态限制（对已结束的号操作；对 WAITING 过号） | 409 |
| S12a-AC-06 | 非本人取消；店员取消不填原因；顾客无权限叫号 | 403；400；403 |
| S12a-AC-07 | 跨营业日：昨天剩下的号；今天号码从 1 开始 | 昨天的 EXPIRED（DAY_END）；今天从 1 |
| S12a-AC-08 | 有人在等时桌位释放；没人等时释放 | 店员收到 `WAITLIST_TABLE_FREE`；不通知 |
| S12a-AC-09 | 店员代客取号；首页摘要 | 不关联顾客；摘要只有组数 |
| S12a-AC-10 | 顾客注销 | 当前号自动取消 |

## 8. 隐私与审计

- 店员列表只显示会员编号；首页摘要只有数量；代取备注提示不要写联系方式。通知日志只记模板和人数。
- 店员的叫号、入座、过号、取消、代取写审计；顾客操作只发事件。
