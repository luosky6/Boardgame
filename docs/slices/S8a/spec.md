# S8a 工单、通知与异常 — 规格（spec）

> 状态：**已冻结 v1（按 2026-12-06 用户拍板编写，自审通过，待用户复核）** · 更新：2026-12-06
> 需求 ID：OPS-01（服务工单）、OPS-02（顾客发起与事件生成）、OPS-03（调度：排序、领取、指派）、OPS-04（员工实时通知）、OPS-09（异常中心）、PLT-02（通知中心与推送适配） · 覆盖 AC：AC-15（工单部分）
> 依赖切片：S4（会话）、S5a（结账、欠款）、S6（待归位）、S7b（通知端口） · 规则来源：[operations-rules.md](../../domain/operations-rules.md) §1、§2、§6，[state-machines.md](../../domain/state-machines.md) §9、§10，[ADR 0005](../../architecture/adr/0005-staff-notification.md)、[ADR 0008](../../architecture/adr/0008-staff-notification-group-bot.md)，[information-architecture.md](../../ui/information-architecture.md) C-06、S-08、M-03

## 1. 目标

- 顾客在 C-06 游玩中心呼叫服务（呼叫店员、教学、规则讲解、清理）→ 生成工单；店员在 S-08 领取、放弃、完成；店长可指派。
- 业务事件自动生成工单：桌游待归位 → 归位工单（归位自动完成，被拿走自动取消）。
- 待领取工单按"类型优先级 + 先到先得"排序，优先级可在后台调。
- 异常中心：欠款、坏账、超时未结账（打烊时）、支付金额不符、作废后到账；事件自动打开 / 关闭；店员手工关闭填原因。
- 通知中心：站内通知（店员端消息中心角标）、常驻平板实时刷新与提示音、企业微信群机器人适配器（模拟）。

## 2. 非目标

- 检查清单、交接班、登记类、工作记录、教学记录（S8b）。
- 维修工单自动生成（送修已有维修记录，S6；需要时店员手建维修工单）。
- 租借逾期、设备离线异常（S12、IoT 轨道）。
- 顾客站内通知中心（顾客提醒仍走订阅消息）。

## 3. 工单（state-machines §9）

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | OPEN | 顾客呼叫；店员新建；事件生成 | `TICKET_CREATED` |
| OPEN | IN_PROGRESS | 店员领取（自己）；店长指派（`ops.ticket.assign`） | `TICKET_CLAIMED` |
| IN_PROGRESS | OPEN | 负责人放弃 | `TICKET_RELEASED` |
| IN_PROGRESS | DONE | 负责人完成（店长可代完成）；归位工单在库存归位时自动完成（无负责人也可） | `TICKET_COMPLETED` |
| OPEN / IN_PROGRESS | CANCELLED | 发起的顾客撤回（只限 OPEN）；店员取消填原因；归位工单在库存被拿到别桌时自动取消 | `TICKET_CANCELLED` |

- 类型：CALL 呼叫店员、CHECKOUT_HELP 结账协助、ORDER 点单、TEACH 教学、RULES 规则讲解、CLEAN 清理、RESHELVE 归位、REPAIR 维修、OTHER 其他。
- 来源 `source`：USER（顾客）/ STAFF（店员新建）/ EVENT（事件生成）。
- 字段：类型、桌位（可空）、桌位会话（可空）、库存（归位、维修）、备注（≤100 字，不写个人资料）、发起顾客、负责人、各状态时间（创建、领取、完成 / 取消）、取消原因。
- **顾客发起**（operations-rules §1）：只能是 CALL / TEACH / RULES / CLEAN；必须是某桌计费中的玩家（绑定了本人）；工单挂在该桌。**同一桌同一类型未完成（OPEN / IN_PROGRESS）的工单只有一条**：重复发起返回已有工单（200，`existing=true`），提示"已在处理"。顾客可撤回自己发起的 OPEN 工单。
- **店员新建**：任意类型，可选桌位、库存、备注（`ops.ticket.handle`）。
- **事件生成**：`GAME_TO_RESHELVE` → RESHELVE 工单（库存去重：同一库存未完成的归位工单只有一条）；`GAME_RESHELVED` → 完成；`GAME_PLACED`（来自待归位）→ 取消。
- **排序**：待领取列表按优先级（数字小在前）再按创建时间；默认优先级 CALL、CHECKOUT_HELP = 1，ORDER = 2，TEACH、RULES = 3，CLEAN = 4，RESHELVE、REPAIR、OTHER = 5。配置 `ops.settings.ticket_priority`，后台可改。
- 列表视图：待领取 / 我的（IN_PROGRESS 且负责人是我）/ 全部（今天营业日内创建的，含已完成、已取消）。
- 顾客在 C-06 看到本桌自己发起的未完成工单状态（待处理 / 处理中）。
- 唯一性：同桌同类型未完成用部分唯一索引 (table_id, type) WHERE status IN (OPEN, IN_PROGRESS) AND source = 'USER'；归位用 (copy_id) WHERE type = RESHELVE AND 未完成。

## 4. 异常（state-machines §10）

| 类型 | 打开 | 自动关闭 |
|---|---|---|
| DEBT 欠款 | `STAFF_CHECKOUT_DEBT`（每张欠款订单一条） | 该订单 `ORDER_PAID` |
| BAD_DEBT 坏账 | `SEAT_WRITTEN_OFF` | 不自动关闭（店长确认后手工关闭） |
| OVERTIME_SEAT 超时未结账 | 打烊时（营业结束时刻）仍有计费中的玩家，每个桌位会话一条；可选：计时超过 `overtime_hours` 也打开（默认关闭） | 该桌位会话里计费中的玩家都关闭（`SEAT_CLOSED` 后检查） |
| PAYMENT_MISMATCH 支付金额不符 | `PAYMENT_AMOUNT_MISMATCH` | 不自动关闭 |
| PAID_ON_VOID 作废后到账 | `PAYMENT_ON_VOID_ORDER` | 不自动关闭（处理退款后手工关闭） |

- 状态：OPEN → RESOLVED（自动）/ DISMISSED（手工，`ops.exception.handle`，必须填原因，写审计）。
- 同一对象同一类型打开中的异常只有一条（部分唯一索引 (type, ref_type, ref_id) WHERE OPEN），重复事件幂等。
- 列表：打开中的（按打开时间倒序）、最近 7 天已关闭的；带桌号、金额（分）、关联对象的跳转（订单 / 桌位会话）。
- 打烊检查由定时任务 `ops.overtime`（每分钟）做：当前时刻已过本营业日营业结束时刻、且今天还没检查过 → 对仍有计费中玩家的桌位会话打开异常。

## 5. 通知中心（PLT-02、OPS-04，ADR 0008）

- `plt.notification`：recipient_type（STAFF_ALL 全体在岗店员 / STAFF 某店员 / USER 顾客）、recipient_id、channel（IN_APP / GROUP_BOT / SUBSCRIBE_MSG）、template、payload（不含个人资料）、status（SENT / FAILED）、created_at；店员已读用 `plt.notification_read(staff_id, notification_id)`。
- 站内通知（IN_APP）：新工单（待领取）、工单被指派给我、新异常。S-09"消息中心"入口和店员标签栏显示未读数；打开 S-08 即标记已读。
- 群机器人（GROUP_BOT）：新工单（呼叫店员、结账协助、教学、规则讲解）、新异常发一条群消息（桌号 + 类型 + 链接），适配器 `GROUP_BOT_PROVIDER=mock|wecom`、`GROUP_BOT_WEBHOOK`（环境变量）。mock 只记日志"模板 + 条数"。发送在事件订阅者里，失败只记日志。
- 平板实时（TABLET）：`GET /plt/stream`（SSE，需店员登录，Authorization 头）推送"有变化"信号（类型：board、tickets、exceptions、notifications），不带业务数据，客户端收到后重新拉接口。断线 3 秒后重连；不能用 SSE 的端（小程序）每 10 秒轮询未读数和列表。小程序端经适配层 `realtime.subscribe(kinds, onChange)` 使用。
- 推送信号来源：订阅相关事件（TICKET_*、EXCEPTION_*、TABLE_LOCKED、TABLE_RELEASED、SEAT_*、CHECKOUT_REQUESTED 等）后，进程内广播。
- 平板提示音：店员端开启"平板模式"（S-09 开关，存本地）后，收到新工单或新异常播放提示音（适配层 `sound.ding()`）。

## 6. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/ops/me/tickets` | 登录（在桌） | 顾客呼叫（type），返回工单与 `existing` |
| GET | `/ops/me/tickets` | 登录 | 本人发起的未完成工单 |
| POST | `/ops/me/tickets/{id}/cancel` | 登录 | 顾客撤回 OPEN 工单 |
| GET | `/ops/tickets?view=open\|mine\|all` | `ops.ticket.handle` | 工单列表 |
| POST | `/ops/tickets` | `ops.ticket.handle` | 店员新建 |
| POST | `/ops/tickets/{id}/claim` · `/release` · `/complete` · `/cancel` | `ops.ticket.handle` | 领取 / 放弃 / 完成 / 取消（取消填原因） |
| POST | `/ops/tickets/{id}/assign` | `ops.ticket.assign` | 指派（staff_id） |
| GET | `/ops/exceptions?view=open\|recent` | `ops.exception.handle` | 异常列表 |
| POST | `/ops/exceptions/{id}/dismiss` | `ops.exception.handle` | 手工关闭（reason） |
| GET / PUT | `/ops/settings` | 读：店员；写：`plt.config.manage` | 工单优先级、超时阈值 |
| GET | `/plt/notifications` · `/plt/notifications/unread-count` · POST `/plt/notifications/read` | 店员 | 站内通知 |
| GET | `/plt/stream` | 店员 | SSE 变化信号 |

## 7. 数据

- `ops.service_ticket`、`ops.exception_case`（erd §8）；`plt.notification`、`plt.notification_read`。迁移 0019 `ops_init`、0020 `plt_notification`。
- 配置 `ops.settings`：`ticket_priority`（类型 → 1~9）、`overtime_hours`（0 = 关闭）。

## 8. 界面

- C-06：呼叫服务区（呼叫店员、教学、规则讲解、清理），已发起的显示"处理中 / 待处理"和撤回。
- S-08 消息中心：工单分页（待领取 / 我的 / 全部；新建工单；领取、放弃、完成、取消、店长指派），异常分页（打开中 / 最近关闭；关闭填原因）。
- S-09：消息中心未读数、平板模式开关；店员标签栏"更多"显示未读角标。
- S-01 桌况：订阅实时信号自动刷新（替换现有手动刷新，保留下拉刷新）。
- 后台 M-06 规则：新增"运营"分页（工单优先级、超时阈值）；M-03 现场管理暂不做（S10）。

## 9. 验收用例

| ID | 用例 | 期望 |
|---|---|---|
| S8a-AC-01 | 在桌顾客呼叫教学；同桌另一顾客再呼叫教学；不在桌的顾客呼叫 | 一条工单，第二次 existing；不在桌 409 `OPS_NOT_SEATED` |
| S8a-AC-02 | 待领取列表排序（呼叫在教学前，同级先到先得）；改优先级后顺序变化 | 正确 |
| S8a-AC-03 | 两个店员并发领取同一工单；放弃后另一人领取；非负责人完成 | 只有一人成功；成功；403 |
| S8a-AC-04 | 店长指派；店员无指派权限 | 负责人改变并通知被指派人；403 |
| S8a-AC-05 | 桌游待归位 → 归位工单；归位 → 完成；另一库存待归位后被别桌拿走 → 取消 | 正确，同一库存不重复 |
| S8a-AC-06 | 代结账转欠款 → DEBT 异常；补缴 → 自动关闭；重复事件 | 打开一次、自动关闭；幂等 |
| S8a-AC-07 | 打烊时仍有计费中玩家 → OVERTIME_SEAT；结账后自动关闭；店员手工关闭不填原因 | 正确；400 |
| S8a-AC-08 | 新工单 / 新异常生成站内通知与群消息（模拟，日志只有模板和条数）；未读数、标记已读 | 正确，通知内容不含个人资料 |
| S8a-AC-09 | SSE：店员连上后有新工单收到 tickets 信号；顾客连接 403 | 正确 |
