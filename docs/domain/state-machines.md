# 状态机与状态转换表

> 状态：**已冻结 v1.1**（议程 D4，2026-12-05；2026-12-06 席位增加空座 EMPTY） · 更新：2026-12-06 · 关联：SES-02~14、GAM-02/05/06、TXN-03/05/12、RSV-03、OPS-01/09 · SPEC §6
> 每张表只列**合法**转换，表里没有的转换一律拒绝。"事件"一列的定义见 [events.md](../architecture/events.md)，权限点见 [permissions.md](permissions.md)。
> 业务规则编号（R1 等）指 [core-flow.md](core-flow.md)。

## 1. 桌位（展示状态，由数据推导）

桌位表只保存 `service_status`（IN_SERVICE / MAINTENANCE）。界面上的三种状态按下面的顺序推导，不单独存储，避免两处数据不一致：

1. `service_status = MAINTENANCE` → **停用**
2. 存在未关闭的桌位会话 → **占用**
3. 其他 → **空闲**

| 从 | 到 | 触发 | 操作者 | 前置条件 | 事件 |
|---|---|---|---|---|---|
| IN_SERVICE | MAINTENANCE | 停用桌位 | 店员 `str.table.maintain` | 没有未关闭的桌位会话 | `TABLE_SERVICE_CHANGED` |
| MAINTENANCE | IN_SERVICE | 恢复桌位 | 店员 `str.table.maintain` | — | `TABLE_SERVICE_CHANGED` |

## 2. 席位 `seat`

席位就是桌上的**座位**。状态：EMPTY 空座（不计时）· ACTIVE 已入桌、计时中 · QUOTED 已报价待支付 · CLOSED 已结账 · CLOSED_WITH_DEBT 代结账转欠款 · REMOVED 已移除（不收费）
是否被认领（`user_id` 是否为空，即是否绑定了用户）是独立属性，不是状态。来源 `origin`（入桌方式，空座为空）：LOCK 锁桌时设为已入桌 / ADDED 锁桌后由店员或付款人设为已入桌 / JOIN 顾客绑定空座时开始计时。

```mermaid
stateDiagram-v2
  [*] --> EMPTY: 锁桌按容量生成 / 加座位
  [*] --> ACTIVE: 锁桌时设为已入桌
  EMPTY --> ACTIVE: 店员或付款人设为已入桌 / 顾客绑定空座
  ACTIVE --> ACTIVE: 认领 · 解除认领 · 修正开始时间 · 移桌 · 改付款人
  ACTIVE --> QUOTED: 发起结账
  QUOTED --> ACTIVE: 取消结账（计时连续）
  QUOTED --> QUOTED: 报价过期后重新报价
  QUOTED --> CLOSED: 订单已支付
  ACTIVE --> CLOSED_WITH_DEBT: 代结账转欠款
  QUOTED --> CLOSED_WITH_DEBT: 代结账转欠款
  ACTIVE --> REMOVED: 移除
  CLOSED --> [*]
  CLOSED_WITH_DEBT --> [*]
  REMOVED --> [*]
```

| 从 | 到 | 触发 | 操作者 | 前置条件 | 事件 |
|---|---|---|---|---|---|
| — | EMPTY / ACTIVE（未认领，LOCK） | 锁桌：按容量生成座位，店员选的 M 个设为已入桌，`started_at` = 锁桌时间 | 店员 `ses.table.lock` | 见 §3；M ≥ 1 | `TABLE_LOCKED`（含座位清单） |
| — | EMPTY | 加座位（座位不够时，超出容量需二次确认） | 店员 `ses.seat.add` | 桌位会话 OPEN | `SEAT_ADDED` |
| EMPTY | ACTIVE（未认领，ADDED） | 设为已入桌（R6），`started_at` = 当前时间或店员填的实际入桌时间 | 店员 `ses.seat.add`，或本桌付款人（只能用当前时间） | 桌位会话 OPEN；时间不早于锁桌时间、不晚于当前时间 | `SEAT_ADDED` |
| EMPTY | ACTIVE（已认领，JOIN） | 顾客选空座绑定，从绑定时开始计时 | 顾客；或店员代入桌 `ses.seat.join_on_behalf` | 同"绑定" | `SEAT_ADDED` + `SEAT_CLAIMED` |
| ACTIVE 未认领 | ACTIVE 已认领 | 绑定：顾客选择已入桌、未绑定的座位，继承其 `started_at` | 顾客；或店员代入桌 | 桌位会话 OPEN；该用户没有计费中的席位（R5）；**没有欠款**（R18）；用户明确确认（R7） | `SEAT_CLAIMED` |
| ACTIVE 已认领 | ACTIVE 未认领 | 移除入桌，且来源为 LOCK 或 ADDED：**只解除绑定**，座位变回同行人，计时不变 | 店员 `ses.seat.remove` | 需填原因 | `SEAT_UNCLAIMED` |
| ACTIVE | REMOVED（原位补一个 EMPTY） | 移除入桌，且来源为 JOIN；或移除一个多登记的未认领座位。不收费；容量以内的座位号补回空座 | 店员 `ses.seat.remove` | 需填原因 | `SEAT_REMOVED` |
| ACTIVE | ACTIVE | 修正开始时间（R28） | 店员 `ses.seat.correct_start` | 需填原因；新时间不晚于当前时间；可一次修正整桌 | `SEAT_START_CORRECTED` |
| ACTIVE | ACTIVE | 换桌 / 合桌 / 拆桌，移到另一个桌位会话 | 店员 `ses.seats.move` | 席位必须是 ACTIVE（报价中的先取消）；目标会话 OPEN，或目标桌空闲时自动锁桌 | `SEATS_MOVED` |
| ACTIVE | ACTIVE | 改付款人：本桌未认领席位挂到新付款人名下 | 当前付款人，或店员 `ses.payer.change` | 新付款人已在本桌认领席位 | `PAYER_CHANGED` |
| ACTIVE | QUOTED | 发起结账：计费截止，生成报价 | 顾客本人（付款人结账时，带上挂在名下的全部同行人席位，R11）；付款人也可以只为部分同行人席位结账（R31）；或店员协助 `ses.checkout.assist` | 不在其他未关闭的结账中 | `CHECKOUT_REQUESTED` |
| QUOTED | ACTIVE | 取消结账：报价作废，按原开始时间继续计时 | 发起人，或店员 `ses.checkout.assist` | 订单尚未支付 | `CHECKOUT_CANCELLED` |
| QUOTED | QUOTED | 报价过期后，按当前时间重新报价（R13） | 系统（在顾客再次进入支付时触发） | 订单尚未支付 | `QUOTE_RENEWED` |
| QUOTED | CLOSED | 订单支付完成 | 系统（订阅 `ORDER_PAID`） | — | `SEAT_CLOSED` |
| ACTIVE / QUOTED | CLOSED_WITH_DEBT | 代结账：按店员录入的实际离开时间计费，未付金额转为欠款（R17） | 店长（默认）`ses.checkout.debt` | 离开时间不早于开始时间、不晚于当前时间；付款人的同行人席位一并处理 | `STAFF_CHECKOUT_DEBT` + `SEAT_CLOSED` |

**关闭后的席位不能恢复。** 关闭后发现计费错误，通过退款或调整订单处理（D5）。

## 3. 桌位会话 `table_session`

| 从 | 到 | 触发 | 操作者 | 前置条件 | 事件 |
|---|---|---|---|---|---|
| — | OPEN | 锁桌：按容量生成座位，已到人数 M（≥1）个设为已入桌，可指定付款人，可关联预约 / 拼团 | 店员 `ses.table.lock` | 桌位 IN_SERVICE 且没有未关闭的会话 | `TABLE_LOCKED` |
| OPEN | RELEASED | **自动释放**：最后一个已入桌的座位进入 CLOSED / CLOSED_WITH_DEBT / REMOVED（空座不算） | 系统 | 没有 ACTIVE / QUOTED 的座位 | `TABLE_RELEASED`（reason=ALL_CLOSED） |
| OPEN | RELEASED | 换桌 / 合桌后，本会话的席位全部被移走 | 系统 | 同上 | `TABLE_RELEASED`（reason=MOVED_OUT） |

**没有强制释放**（2026-12-05 决定）：店员必须把剩余席位逐个处理掉（协助结账、代结账转欠款或移除），最后一个处理完后自动释放。

## 4. 库存 `game_copy` 与在桌记录 `table_placement`

```mermaid
stateDiagram-v2
  [*] --> ON_SHELF
  ON_SHELF --> ON_TABLE: 登记在桌
  TO_RESHELVE --> ON_TABLE: 被另一桌直接拿走
  ON_TABLE --> ON_TABLE: 改桌 / 修正桌号
  ON_TABLE --> ON_SHELF: 店员归位
  ON_TABLE --> TO_RESHELVE: 桌位释放
  TO_RESHELVE --> ON_SHELF: 店员归位
  ON_SHELF --> INSPECTION
  ON_SHELF --> MAINTENANCE
  ON_TABLE --> MAINTENANCE: 游玩中损坏
  TO_RESHELVE --> INSPECTION
  INSPECTION --> ON_SHELF
  INSPECTION --> MAINTENANCE
  MAINTENANCE --> ON_SHELF
  ON_SHELF --> RETIRED
  MAINTENANCE --> RETIRED
```

| 从 | 到 | 触发 | 操作者 | 前置条件 | 事件 |
|---|---|---|---|---|---|
| ON_SHELF | ON_TABLE | 扫盒子或从列表选择，登记到某桌 | 顾客（只能登记到自己已认领席位所在的桌）；店员 `gam.placement.manage` | 目标桌有 OPEN 会话；扩展需要本桌已有兼容的基础版（AC-09），否则拒绝，店员可覆盖 ◐ | `GAME_PLACED` |
| TO_RESHELVE | ON_TABLE | 同上：另一桌直接拿去（R29） | 同上 | 同上；对应的归位工单自动取消 | `GAME_PLACED` |
| ON_TABLE | ON_TABLE | 改桌或修正桌号（R27） | 顾客或店员 | 目标桌有 OPEN 会话；旧记录结束（MOVED / CORRECTED），新建一条 | `GAME_MOVED` |
| ON_TABLE / TO_RESHELVE | ON_SHELF | 归位 | **只有店员** `gam.reshelve`（R30） | — | `GAME_RESHELVED` |
| ON_TABLE | TO_RESHELVE | 桌位释放时仍在桌上（R20） | 系统（订阅 `TABLE_RELEASED`） | — | `GAME_TO_RESHELVE` |
| ON_SHELF / TO_RESHELVE | INSPECTION | 送检（例如怀疑缺件） | 店员 `gam.copy.status` | — | `ASSET_STATE_CHANGED` |
| ON_SHELF / ON_TABLE / INSPECTION | MAINTENANCE | 送修 | 店员 `gam.copy.status` | 从 ON_TABLE 送修时结束在桌记录 | `ASSET_STATE_CHANGED` |
| INSPECTION / MAINTENANCE | ON_SHELF | 检查通过或修复后上架 | 店员 `gam.copy.status` | — | `ASSET_STATE_CHANGED` |
| ON_SHELF / MAINTENANCE | RETIRED | 退役 | 店长 `gam.catalog.manage` | — | `ASSET_STATE_CHANGED` |

租借相关的状态（RENTED，以及归还后的 INSPECTION）在 S12 补充。

## 5. 结账 `checkout`

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | OPEN | 发起结账（含 1 个或多个席位），TXN 生成订单 | `CHECKOUT_REQUESTED` |
| OPEN | CANCELLED | 取消结账；订单作废 | `CHECKOUT_CANCELLED` |
| OPEN | COMPLETED | 订单支付完成，或代结账转欠款 | `SEAT_CLOSED`（每个席位一条） |

报价过期后重新报价：作废旧订单，生成新订单，结账本身仍为 OPEN。

## 6. 订单 `sales_order` 与支付 `payment`

| 对象 | 从 | 到 | 触发 | 事件 |
|---|---|---|---|---|
| 订单 | — | QUOTED 待支付 | 结账报价，带 `quote_expires_at` | `QUOTE_CREATED` |
| 订单 | — | OUTSTANDING 欠款 | 代结账转欠款 | `QUOTE_CREATED` |
| 订单 | QUOTED | VOIDED 作废 | 取消结账，或过期重报 | `ORDER_VOIDED` |
| 订单 | QUOTED / OUTSTANDING | PAID | 已确认的支付金额达到应付金额 | `ORDER_PAID` |
| 订单 | PAID | PARTIALLY_REFUNDED / REFUNDED | 退款（D5） | `REFUND_ISSUED` |
| 支付 | — | INITIATED | 发起线上支付 | — |
| 支付 | INITIATED | CONFIRMED | 服务端验签回调，或主动查询确认 | `PAYMENT_CONFIRMED` |
| 支付 | INITIATED | FAILED / CLOSED | 支付失败或超时关闭 | — |
| 支付 | — | CONFIRMED | 店员登记线下收款或美团券 `txn.payment.offline` | `PAYMENT_CONFIRMED` |

- 已经有部分支付（例如储值已扣一部分）的订单不再过期。
- 报价过期之前发起、过期之后才回调成功的支付，照常入账。

## 7. 预约 `reservation`

| 从 | 到 | 触发 | 操作者 | 事件 |
|---|---|---|---|---|
| — | PENDING | 创建预约；需要押金时等待支付 ◐ | 顾客 | `RESERVATION_CREATED` |
| PENDING | CONFIRMED | 押金已付，或无需押金 / 店员确认 ◐ | 系统 / 店员 `rsv.manage` | `RESERVATION_CONFIRMED` |
| PENDING / CONFIRMED | CANCELLED | 顾客或店员取消（押金退还规则 D5） | 顾客 / 店员 | `RESERVATION_CANCELLED` |
| CONFIRMED | ARRIVED | 锁桌时关联了这条预约 | 系统（订阅 `TABLE_LOCKED`） | `RESERVATION_ARRIVED` |
| CONFIRMED | NO_SHOW | 超过保留时间未到（时长可配置 ◐），释放预留桌位 | 系统 | `RESERVATION_NO_SHOW` |

## 8. 拼团 `party`

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | OPEN | 发起拼团 | `PARTY_CREATED` |
| OPEN | FULL | 人数达到上限（自动） | `PARTY_JOINED` |
| FULL | OPEN | 有人退出 | `PARTY_LEFT` |
| OPEN / FULL | CONFIRMED | 成团：达到最低人数后由发起人确认，或到截止时间自动判断 ◐ | `PARTY_CONFIRMED` |
| OPEN / FULL / CONFIRMED | CANCELLED | 发起人或店员取消；截止时人数不足 ◐ | `PARTY_CANCELLED` |
| CONFIRMED | COMPLETED | 锁桌时关联了这个拼团 | `PARTY_ARRIVED` |

## 9. 工单 `service_ticket`

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | OPEN | 顾客呼叫、店员创建，或业务事件自动生成（例如归位） | `TICKET_CREATED` |
| OPEN | IN_PROGRESS | 店员领取，或店长指派 | `TICKET_CLAIMED` |
| IN_PROGRESS | OPEN | 店员放弃 | `TICKET_RELEASED` |
| IN_PROGRESS | DONE | 完成；归位工单在库存归位时自动完成 | `TICKET_COMPLETED` |
| OPEN / IN_PROGRESS | CANCELLED | 取消；归位工单在库存被别桌拿走时自动取消 | `TICKET_CANCELLED` |

## 10. 异常 `exception_case`

| 类型 | 何时打开 | 何时自动关闭 |
|---|---|---|
| DEBT 欠款 | `STAFF_CHECKOUT_DEBT` | 对应订单 `ORDER_PAID` |
| OVERTIME_SEAT 超时未结账 | 席位计时超过阈值，或营业结束时仍有计费中的席位（阈值可配置 ◐） | 席位关闭 |
| RENTAL_OVERDUE 租借逾期 | S12 | S12 |
| DEVICE_OFFLINE 设备离线 | IoT 轨道 | 设备恢复 |

所有类型都可以由店员手工关闭（DISMISSED），需填原因。

"人数不符"不再由系统自动检测：席位模型下，实际人数与席位数不同时，店员直接加席位或移除多余席位。

## 11. 之后的切片

| 对象 | 状态 | 何时细化 |
|---|---|---|
| 租借 `rental` | ACTIVE / OVERDUE / RETURNED / EXCEPTION | S12 |
| 等位 `waitlist_ticket` | WAITING / CALLED / SEATED / EXPIRED / CANCELLED | S12 |
