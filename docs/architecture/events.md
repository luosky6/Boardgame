# 领域事件

> 状态：**已冻结 v1**（议程 D4；S2 新增 IAM、STR 事件；S3 新增 GAM 标签与导入事件；2026-12-06 按 core-flow v2 修订 SES 事件；S5a 按实现校准结账与 TXN 事件；S7a 预约与押金事件；S8a 工单与异常事件；S8b 交接班事件；S10a 优惠券事件） · 更新：2026-12-06 · 关联：DAT-01 · SPEC §7

## 1. 事件信封（所有事件必须包含的字段）

| 字段 | 说明 |
|---|---|
| `event_id` | 全局唯一 |
| `event_type` | 例如 `SEAT_BOUND` |
| `schema_version` | payload 的版本号 |
| `store_id` | 门店 |
| `entity_refs` | 关联实体的 ID |
| `occurred_at` / `received_at` | 业务发生时间 / 系统接收时间（UTC） |
| `source_type` | SYSTEM_FACT / DEVICE_OBSERVATION / STAFF_REPORTED / USER_REPORTED / INFERRED / EXTERNAL |
| `source_method` | 产生方式，例如 nfc、qr、staff_app、callback |
| `actor` | 操作人或设备 |
| `idempotency_key` | 幂等键 |
| `correction_of` | 如果是修正事件，指向被修正的原事件 |

**规则**：
- 事件在业务事务内写入 outbox，提交后再发布。
- 原始事件和派生事件分开存储。
- 敏感字段（手机号、支付凭据）不得写入事件和埋点。

## 2. 投递规则

- 发布：业务事务内写 `plt.outbox`，提交后由进程内调度器投递给订阅者；失败重试，次数和间隔可配置。
- 订阅：每个订阅者用 `plt.consumed_event` 去重，**必须幂等**。同一实体的事件按 `occurred_at` 顺序处理。
- 所有事件同时由 DAT 写入 `business_event`，下表的"订阅者"一列不再重复写 DAT。
- 同步与异步的分工：同一用户操作内必须马上成立的事情（例如钱包扣款、核销权益）走对方 service 的同步调用；其余的副作用一律走事件。
- payload 只放 ID 和必要的业务字段，不放手机号、昵称等个人资料。

## 3. 事件目录

### SES 营业会话

| 事件 | 关键 payload | 订阅者 → 动作 |
|---|---|---|
| `TABLE_LOCKED` | table_session_id, table_id, seat_ids, links(预约/拼团) | RSV → 关联的预约变为 ARRIVED、拼团变为 COMPLETED；PLT → 推送平板 |
| `SEAT_ADDED` | table_session_id, seat_ids, started_at | PLT → 推送平板（给已锁定的桌再登记玩家） |
| `SEAT_BOUND` | seat_id, user_id, by(STAFF/USER) | PLT → 推送平板（顾客扫码绑定时提醒店员，绑错可解除）；MBR（`mbr.points.visit`）→ 每营业日第一次发到店积分，再检查徽章（S18） |
| `SEAT_UNBOUND` | seat_id, user_id, reason | PLT → 通知被解除绑定的用户 |
| `SEAT_REMOVED` | seat_id, user_id(可空), reason | PLT → 通知被移除的用户 |
| `SEAT_START_CORRECTED` | seat_ids, old_started_at, new_started_at, reason | — |
| `SEATS_MOVED` | seat_ids, from_session_id, to_session_id, to_table_id | GAM → 若店员选择一起移动，转移在桌记录；PLT → 推送平板 |
| `CHECKOUT_REQUESTED` | checkout_id, seat_ids, order_id, total_fen（跨桌结账按桌位会话各发一条，seat_ids 是本桌的） | OPS → 如有超时异常，标记为处理中 |
| `CHECKOUT_CANCELLED` | checkout_id, seat_ids | — |
| `QUOTE_RENEWED` | checkout_id, seat_ids, old_order_id, order_id, total_fen | — |
| `SEAT_CLOSED` | seat_ids, close_type(PAID/DEBT/WRITTEN_OFF), order_id, checkout_id(PAID 时) | OPS → 关闭该玩家的超时异常；PLT → 玩家被别人结账时通知绑定的用户 |
| `SEAT_WRITTEN_OFF` | seat_id, order_id, total_fen, reason | OPS → 打开 BAD_DEBT 异常（S5） |
| `STAFF_CHECKOUT_DEBT` | seat_id, user_id, order_id, total_fen, reason（每个玩家一条，各一张欠款订单） | OPS → 打开 DEBT 异常 |
| `TABLE_RELEASED` | table_session_id, table_id, reason, moved_to_table_id(可选，整桌换桌移空时) | GAM → 桌上库存转为待归位；有 moved_to_table_id 且目标桌开台时随桌移动（S6）；PLT → 推送平板 |

调换绑定不单独设事件：对原来绑定的玩家发 `SEAT_UNBOUND`，对新绑定的玩家发 `SEAT_BOUND`(by=STAFF)。

### STR 门店

| 事件 | 关键 payload | 订阅者 → 动作 |
|---|---|---|
| `TABLE_SERVICE_CHANGED` | table_id, service_status, reason | PLT → 推送平板 |
| `TABLE_TAG_ISSUED` | table_id, kind(QR/NFC) | —（payload 不含令牌）（S2） |

### IAM 身份

| 事件 | 关键 payload | 订阅者 → 动作 |
|---|---|---|
| `USER_REGISTERED` | user_id, channel（渠道编号，可空；S13a）, referrer_id（邀请人，可空；S18） | DAT 记获客来源（每个新用户一条，渠道不存在或停用时为空）（S13a）；MBR 记邀请关系（S18） |
| `TITLE_RATED` | user_id, title_id（S18；只在第一次给该作品打分时发，改分、撤销不发） | MBR 发评分积分、检查徽章 |
| `USER_DELETED` | user_id | 各模块按 privacy.md §3 处理自己的数据；DAT 删除该用户的个人报告快照（S9b）和获客来源（S13a）；MBR 删除顾客画像和自动化执行记录（S13b）；GAM `gam.wishlist` 删除想玩清单（S10b） |
| `STAFF_BOUND` | staff_id, user_id, role_id | —（邀请码绑定或按编号添加）（S2） |
| `STAFF_DISABLED` | staff_id, user_id | —（会话在下次请求时失效，不依赖订阅者）（S2） |

### GAM 桌游资产

| 事件 | 关键 payload | 订阅者 → 动作 |
|---|---|---|
| `GAME_PLACED` | copy_id, table_session_id, table_id, from_status, placed_by_type | OPS → 若来自待归位，取消归位工单（S8）；MBR/PLT → 想玩清单提醒（S10 之后）。来源：顾客 USER_REPORTED，店员 STAFF_REPORTED（S6） |
| `GAME_MOVED` | copy_id, from_table_id, to_table_id, reason(MOVED/CORRECTED) | —（整桌换桌时由 GAM 订阅 `TABLE_RELEASED` 发出，S6） |
| `GAME_TO_RESHELVE` | copy_id, table_id | OPS → 生成归位工单（S8；S6 期间待办即 S-05 待归位列表） |
| `GAME_RESHELVED` | copy_id, shelf_zone_id | OPS → 完成归位工单；PLT → 想玩清单提醒 |
| `ASSET_STATE_CHANGED` | copy_id, from_status, to_status, reason | —（S3：送检、送修、上架、退役） |
| `ASSET_TAG_BOUND` | asset_id, kind(NFC/QR/UHF) | —（payload 不含令牌或 EPC）（S3） |
| `ASSET_TAG_REVOKED` | asset_id, kind | —（S3） |
| `GAME_CATALOG_IMPORTED` | batch_id, new_titles, new_editions, new_copies, matched_copies | —（批量导入整批完成）（S3） |
| `RENTAL_CREATED` | rental_id, copy_id, status, days, deposit_fen | —（S12b） |
| `RENTAL_STARTED` | rental_id, copy_id, due_at | —（S12b：不收押金时随登记发出；收押金时付清后发出） |
| `RENTAL_CANCELLED` | rental_id, copy_id, reason | —（S12b） |
| `RENTAL_OVERDUE` | rental_id, copy_id | OPS → 打开 RENTAL_OVERDUE 异常（S12b；顾客通知由 GAM 直接发） |
| `RENTAL_EXTENDED` / `RENTAL_RETURNED` / `RENTAL_LOST` | rental_id, copy_id, due_at / condition, fee_fen / damage_fen | OPS → 关闭 RENTAL_OVERDUE 异常（S12b） |

### TXN 交易

| 事件 | 关键 payload | 订阅者 → 动作 |
|---|---|---|
| `QUOTE_CREATED` | order_id, source_type(CHECKOUT/SEAT_DEBT/WRITE_OFF/MEMBERSHIP/TOPUP/PRODUCT/RSV_DEPOSIT), source_id, status, total_fen, seat_ids | — |
| `ORDER_VOIDED` | order_id, reason | — |
| `ORDER_ADJUSTED` | order_id, kind(DISCOUNT/ROUND_OFF/WAIVE), amount_fen(负数), total_fen（原因记在审计和订单行） | —（S5a） |
| `PAYMENT_CONFIRMED` | payment_id, channel, amount_fen | — |
| `PAYMENT_AMOUNT_MISMATCH` | payment_id, expected_fen, got_fen | OPS → 异常（S8；回调金额与支付记录不一致，未入账） |
| `PAYMENT_ON_VOID_ORDER` | order_id, payment_id, status, paid_fen | OPS → 多收异常（S8；订单作废后才收到的支付照常入账并标记 overpaid） |
| `ORDER_PAID` | order_id, source_type, source_id, bill_to_user_id, total_fen | SES → 关闭玩家、完成结账；（MBR 的开通 / 入账 / 核销在付清事务里同步完成，不订阅）；RSV（`rsv.deposit`，source_type=RSV_DEPOSIT）→ 待付押金的预约确认；预约已取消时自动全额退还；GAM（`gam.rental`，source_type=RENTAL_DEPOSIT）→ 待付押金的租借生效，已取消时自动全额退还（S12b）；OPS → 关闭 DEBT 异常；MBR（`mbr.points.spend`）→ 时长费、商品订单按实付发消费积分，首次得分时给邀请人发带新人积分，再检查徽章（S18） |
| `PRODUCT_ORDERED` | seat_id, charge_ids, order_id(下单即付时), items[{product_id, name, qty}] | —（S5c） |
| `CHARGE_CANCELLED` | charge_id, seat_id, amount_fen（原因记审计） | — |
| `VOUCHER_REDEEMED` | redemption_id, order_id, payment_id, platform, voucher_type_id, amount_fen | — |
| `VOUCHER_REVERSED` | redemption_id, order_id, refund_id | — |
| `COUPON_ISSUED` | template_id, coupon_ids, user_id | —（S10a；原因记审计。S13b 自动化运营以系统身份发券也发此事件） |
| `COUPON_APPLIED` | order_id, coupon_id, old_coupon_id, total_fen | —（S10a；顾客在 C-07 换券 / 不用券） |
| `COUPON_USED` | coupon_id, order_id | —（S10a；订单付清时） |
| `RECONCILIATION_COMPLETED` | batch_id, channel, platform, business_day, internal_fen, external_fen, diff_count | OPS → 对账差异异常（S8） |
| `RECONCILIATION_ITEM_RESOLVED` | batch_id, item_id, result（说明记审计） | — |
| `REFUND_ISSUED` | refund_id, order_id, payment_id, channel, amount_fen, overpaid_fen(其中退多收的部分，S51) | 只在退款成功时发布（S28e）。会员卡、充值、储值的退款处理在同一事务里同步调用 MBR，不订阅；MBR（`mbr.points.reverse`）→ 按退款比例扣回消费积分（不含退多收的部分），余额不够扣到 0 为止（S18） |
| `REFUND_FAILED` | refund_id, order_id, payment_id, channel, amount_fen | 处理中的线上退款最后失败（S28e）；OPS `ops.refund` → 打开"退款失败"异常（ref_type REFUND） |
| `DEPOSIT_FORFEITED` | order_id, reason, amount_fen（已付 − 已退） | —（S7a；押金没收，日报按没收时刻计入收入） |

### MBR 会员

S5b 起，付清后的开通、入账、核销由 TXN 在付清事务里同步调用 MBR 完成（不靠订阅 `ORDER_PAID`），下面的事件只用于通知和统计。

| 事件 | 关键 payload | 订阅者 → 动作 |
|---|---|---|
| `MEMBERSHIP_ACTIVATED` | membership_id, product_id, benefit_version_id, valid_from_day, valid_to_day, order_id, renewal（user_id 在 entity_refs） | PLT → 通知（S9） |
| `MEMBERSHIP_SUSPENDED` / `MEMBERSHIP_RESUMED` | membership_id（原因记审计） | — |
| `MEMBERSHIP_REFUNDED` | membership_id, order_id, from_status（S5c） | — |
| `ENTITLEMENT_REDEEMED` | membership_id, order_id, seat_id, business_day, amount_fen | — |
| `WALLET_CHANGED` | type, bucket, amount_fen, ref_type, ref_id（entity_key `mbr.wallet:<账户>`，不含余额） | — |
| `STUDENT_VERIFIED` / `STUDENT_REVOKED` | verification_id, valid_to / reason 记审计（user_id 在 entity_refs） | — |
| `MEMBERSHIP_EXPIRED` | （按日期推导，暂不发布；S9 通知时再定） | — |

### RSV 预约与组局

| 事件 | 关键 payload | 订阅者 → 动作 |
|---|---|---|
| `RESERVATION_CREATED` / `_CONFIRMED` / `_CANCELLED` / `_ARRIVED` / `_NO_SHOW` | reservation_id, start_at, party_size, held_table_id；CREATED 带 deposit_fen；CANCELLED 带 by(USER/STAFF/SYSTEM)、from_status；ARRIVED 带 table_session_id（不含用户资料，S7a） | RSV（`rsv.arrived`）→ ARRIVED 后押金原路退回；PLT → 通知顾客和平板（S7b 通知适配器） |
| `PARTY_CREATED` / `PARTY_JOINED` / `PARTY_LEFT` / `PARTY_CONFIRMED` / `PARTY_UNCONFIRMED` / `PARTY_CANCELLED` / `PARTY_ARRIVED` / `PARTY_ENDED` | party_id, start_at, member_count, min_size, max_size, title_id；CANCELLED 带 by(USER/STAFF/SYSTEM)、from_status、actor_user_id（操作人，不通知他自己）；ARRIVED 带 table_session_id；ENDED 带 arrived=false（不含昵称等资料，S7b） | RSV（`rsv.party.confirmed`、`rsv.party.cancelled`）→ 经 PLT 通知端口发成团 / 取消提醒（订阅消息；模拟实现只记模板和人数） |

### OPS 运营

| 事件 | 关键 payload | 订阅者 → 动作 |
|---|---|---|
| `TICKET_CREATED` / `_CLAIMED` / `_NOTED`（顾客再次叫店员教学，备注换成新的一步，不再通知；S31） / `_RELEASED` / `_COMPLETED` / `_CANCELLED` | ticket_id, type, source, table_id, table_code, assignee_staff_id；`_CLAIMED` 带 by（CLAIM/ASSIGN/HANDOVER，HANDOVER = 接班时处理中工单转给接班人，S8b） | PLT `plt.notify.ticket`：`TICKET_CREATED` → 全体店员站内通知（RESHELVE 不发），CALL / CHECKOUT_HELP / TEACH / RULES 同时发群机器人；`_CLAIMED` by=ASSIGN → 通知被指派人。PLT `plt.signal` → SSE 信号 `tickets`（S8a） |
| `EXCEPTION_RAISED` / `EXCEPTION_RESOLVED`（自动关闭和手工关闭都发，payload 带 status） | case_id, type, ref_type, ref_id, table_code, amount_fen | PLT `plt.notify.exception`：`EXCEPTION_RAISED` → 站内 + 群机器人；`plt.signal` → SSE 信号 `exceptions`（S8a） |
| `HANDOVER_CREATED` / `HANDOVER_ACKNOWLEDGED` / `HANDOVER_CANCELLED` | handover_id, from_staff_id, to_staff_id；CREATED 带 tickets / exceptions / checklist（汇总条数）；ACKNOWLEDGED 带 moved_tickets | PLT `plt.notify.handover`：CREATED → 全体店员站内"交班：等待接班"；ACKNOWLEDGED → 通知交班人。`plt.signal` → SSE 信号 `handover`（S8b） |

OPS 订阅（S8a）：`ops.reshelve`（`GAME_TO_RESHELVE` 开归位工单；`GAME_RESHELVED` 完成；`GAME_PLACED` 取消）、`ops.debt`（`STAFF_CHECKOUT_DEBT` → DEBT，`SEAT_WRITTEN_OFF` → BAD_DEBT，`ORDER_PAID` 自动关闭 DEBT）、`ops.payment`（`PAYMENT_AMOUNT_MISMATCH`、`PAYMENT_ON_VOID_ORDER`）、`ops.overtime`（`SEAT_CLOSED` / `SEAT_REMOVED` / `SEATS_MOVED` / `TABLE_RELEASED` → 桌会话没人计时了就自动关闭超时异常）。
PLT `plt.signal` 还把 SES 桌况类事件映射成 SSE 信号 `board`；站内通知写入后发 `notifications`。信号只说"哪类变了"，页面收到后自己重新拉接口。

### RUL 规则助手（S24a）

| 事件 | payload | 订阅 |
|---|---|---|
| `RULES_ASKED` | message_id, kb_id, result, fallback, reused, inferred, duration_ms, review（S29：二次核对结果 SAME / DIFF / FAILED，空 = 不需要）, learning（S31：是不是学规则途中问的）；不带问答原文和提问人 | — |
| `RULES_FEEDBACK` | message_id, kb_id, helpful, reason（可空） | — |

RUL 订阅：`rul.privacy`（`USER_DELETED` → 删除本人的问答记录）。

AGT 订阅：`agt.privacy`（`USER_DELETED` → 删除本人的门店助手对话 `agt_message`；运行记录和账本只有哈希，保留）（S27a）。

### IOT（独立轨道）

| 事件 | payload | 订阅 |
|---|---|---|
| `DEVICE_OFFLINE` / `DEVICE_ONLINE` | device_id, code | OPS `ops.device`：OFFLINE 打开异常"设备离线"（ref_type DEVICE），ONLINE 自动关闭；PLT 通知文案"设备离线"（I0） |

I0 不发观测类事件：读数量大，状态和建议直接存在 IOT 自己的表里，后台按需查询。`RFID_TAG_OBSERVED`、`ASSET_ZONE_CONFIRMED`、`RFID_BINDING_CONFLICT` 到 I3（可信自动绑定）需要别的模块订阅时再加。

注意：`ASSET_ZONE_CONFIRMED` 只表示算法判断出了资产所在区域，不代表已经登记为在桌；登记在桌仍要调用 GAM 的接口。

## 4. 定时任务产生的动作

| 任务 | 所属模块 | 动作 |
|---|---|---|
| 超时未结账（`ops.overtime`，每分钟） | OPS | 读取 SES 的计费中桌会话（`billing_sessions`）：打烊后仍在计时，或计时超过 `overtime_hours`（>0 时）→ 打开 OVERTIME_SEAT 异常；每个桌会话只开一次（S8a） |
| 预约爽约与押金过期（`rsv.sweep`，每分钟） | RSV | CONFIRMED 且超过开始时间 `no_show_minutes` → NO_SHOW、押金没收；PENDING 且押金订单过期（或已到开始时间）未付 → 作废订单、CANCELLED |
| 拼团截止与结束（`rsv.party.sweep`，每分钟） | RSV | OPEN 且到了截止时间 → CANCELLED（SYSTEM，通知成员）；CONFIRMED 且结束时间已过、没有到店 → COMPLETED（`PARTY_ENDED`），S7b |
| 拼团截止检查 | RSV | 到截止时间人数不足的拼团自动取消（达到最低人数时已自动成团） |
| 会员到期 | MBR | 到期的会员 → EXPIRED |
| 支付超时关闭（`txn.payment.sweep`，每分钟） | TXN | INITIATED 且过了 `expires_at` 的支付（每次最多 50 笔，每笔单独事务）：先向平台查单，已付 → 照回调入账；没付 → 平台关单，再改为 CLOSED；金额不符 → 报 `PAYMENT_AMOUNT_MISMATCH`、改为 FAILED；平台报错 → 保持 INITIATED，下次再试（S28a） |
| 退款结果查询（`txn.refund.sweep`，每分钟） | TXN | 处理中的退款（每次最多 50 笔，每笔单独事务）：发起不到 1 小时的每分钟查，更早的每 30 分钟查；平台没有这笔 → 用同一编号重新提交；平台报错 → 保持处理中（S28e） |
| 营业日汇总 | DAT | 生成 `daily_metric` |
| 中断的提问（`rul.sweep`，每分钟） | RUL | 5 分钟还没完成的提问标为失败，费用按预留的最大值计入（S24a） |
| 问答到期清理（`rul.purge`，每天） | RUL | 删除超过 `retention_days` 的问答记录（S24a） |
| outbox 投递 | PLT | 投递未发布的事件 |
