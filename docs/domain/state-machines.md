# 状态机与状态转换表

> 状态：**已冻结 v2**（议程 D4，2026-12-05；2026-12-06 §2、§3 按 core-flow v2 改写；S5a 校准 §2 结账相关行、§5、§6 加 WRITTEN_OFF；S5b 加 §10a 会员卡；S7a 校准 §7 预约；S8b 加 §10d 交接班、工单改派） · 更新：2026-12-06 · 关联：SES-02~14、GAM-02/05/06、TXN-03/05/12、RSV-03、OPS-01/09 · SPEC §6
> 每张表只列**合法**转换，表里没有的转换一律拒绝。"事件"一列的定义见 [events.md](../architecture/events.md)，权限点见 [permissions.md](permissions.md)。
> 业务规则编号（R1 等）指 [core-flow.md](core-flow.md)。

## 1. 桌位（展示状态，由数据推导）

桌位表只保存 `service_status`（IN_SERVICE / MAINTENANCE）。界面上的三种状态按下面的顺序推导，不单独存储，避免两处数据不一致：

1. `service_status = MAINTENANCE` → **停用**
2. 存在未关闭的桌位会话 → **占用**
3. 其他 → **空闲**；空闲且有指定该桌的未到店预约时，显示为**已预定**（S7，见 §7）

| 从 | 到 | 触发 | 操作者 | 前置条件 | 事件 |
|---|---|---|---|---|---|
| IN_SERVICE | MAINTENANCE | 停用桌位 | 店员 `str.table.maintain` | 没有未关闭的桌位会话 | `TABLE_SERVICE_CHANGED` |
| MAINTENANCE | IN_SERVICE | 恢复桌位 | 店员 `str.table.maintain` | — | `TABLE_SERVICE_CHANGED` |

## 2. 玩家 `seat`

一个玩家就是一个人的计费单位。状态：ACTIVE 计时中 · QUOTED 已报价待支付 · CLOSED 已结账 · CLOSED_WITH_DEBT 代结账转欠款 · WRITTEN_OFF 坏账 · REMOVED 已移除（不收费）
是否绑定了用户（`user_id` 是否为空）是独立属性，不是状态，也不影响计时（core-flow R9）。

```mermaid
stateDiagram-v2
  [*] --> ACTIVE: 店员入桌登记
  ACTIVE --> ACTIVE: 绑定 · 解除绑定 · 调换绑定 · 修正开始时间 · 移桌
  ACTIVE --> QUOTED: 被选进结账单
  QUOTED --> ACTIVE: 取消结账（计时连续）
  QUOTED --> QUOTED: 报价过期后重新报价
  QUOTED --> CLOSED: 订单已支付
  ACTIVE --> CLOSED_WITH_DEBT: 代结账转欠款（已绑定）
  ACTIVE --> WRITTEN_OFF: 登记坏账（未绑定）
  ACTIVE --> REMOVED: 移除
  CLOSED --> [*]
  CLOSED_WITH_DEBT --> [*]
  WRITTEN_OFF --> [*]
  REMOVED --> [*]
```

| 从 | 到 | 触发 | 操作者 | 前置条件 | 事件 |
|---|---|---|---|---|---|
| — | ACTIVE | 入桌登记 N 个玩家，`started_at` = 登记时间（R1、R3）；可同时扫会员码绑定其中几个 | 店员 `ses.seat.add`；空闲桌同时需要 `ses.table.lock` | 桌位 IN_SERVICE；人数不受容量限制（R6）；绑定的用户满足 R5、R18 | 空闲桌：`TABLE_LOCKED`（含玩家清单）；否则 `SEAT_ADDED`；绑定另发 `SEAT_BOUND` |
| ACTIVE 未绑定 | ACTIVE 已绑定 | 绑定（R10） | 顾客扫桌位码自选；或店员扫会员码 `ses.seat.bind` | 已登录；没有其他计费中的玩家（R5）；**没有欠款**（R18）；用户明确确认（R7） | `SEAT_BOUND` |
| ACTIVE 已绑定 | ACTIVE 未绑定 | 解除绑定（绑错了人），计时不变 | 店员 `ses.seat.bind` | 需填原因 | `SEAT_UNBOUND` |
| ACTIVE | ACTIVE | 调换两个玩家的绑定 | 店员 `ses.seat.bind` | 需填原因；两个玩家在同一桌位会话 | `SEAT_UNBOUND` + `SEAT_BOUND` |
| ACTIVE | REMOVED | 移除登记错的玩家，不收费 | 店员 `ses.seat.remove` | 需填原因 | `SEAT_REMOVED` |
| ACTIVE | ACTIVE | 修正开始时间（R28） | 店员 `ses.seat.correct_start` | 需填原因；不早于本营业日开始、不晚于当前时间；可一次修正整桌 | `SEAT_START_CORRECTED` |
| ACTIVE | ACTIVE | 换桌 / 合桌 / 拆桌，移到另一个桌位会话 | 店员 `ses.seats.move` | 玩家必须是 ACTIVE（结账中的先取消）；目标会话 OPEN，或目标桌空闲时自动锁桌 | `SEATS_MOVED` |
| ACTIVE | QUOTED | 被选进结账单：计费截止，生成报价（R12） | 只有店员：全店任意计费中的玩家，可跨桌合并 `ses.checkout.assist`（R12、R15） | 不在其他未完成的结账单中（R32） | `CHECKOUT_REQUESTED` |
| QUOTED | ACTIVE | 取消结账：报价作废，按原开始时间继续计时 | 店员 `ses.checkout.assist` | 订单没有任何付款、没有进行中的线上支付 | `CHECKOUT_CANCELLED` |
| QUOTED | QUOTED | 重新报价：按当前时间重新计费（填了实际离开时间的玩家不变，R13） | 店员 `ses.checkout.assist`（S-07 打开过期报价时提示） | 订单没有任何付款、没有进行中的线上支付 | `QUOTE_RENEWED` |
| QUOTED | CLOSED | 订单支付完成 | 系统（订阅 `ORDER_PAID`） | — | `SEAT_CLOSED` |
| ACTIVE | CLOSED_WITH_DEBT | 代结账：按实际离开时间计费，未付金额转为该玩家绑定用户的欠款（R17） | 店长（默认）`ses.checkout.debt` | 玩家已绑定；离开时间不早于开始时间、不晚于当前时间 | `STAFF_CHECKOUT_DEBT` + `SEAT_CLOSED` |
| ACTIVE | WRITTEN_OFF | 登记坏账：按实际离开时间计费，金额记为坏账（R34） | 店长（默认）`ses.checkout.write_off` | 玩家未绑定；需填原因 | `SEAT_WRITTEN_OFF` + `SEAT_CLOSED` |

结账中（QUOTED）的玩家要转欠款或坏账，先取消结账；已有部分付款的结账单只能收齐或免单（S5a 决定）。QUOTED 的玩家也不能移动、移除、修正开始时间、绑定或解除绑定（R23）。

**关闭后的玩家不能恢复。** 关闭后发现计费错误，通过退款或调整订单处理（D5）。

## 3. 桌位会话 `table_session`

| 从 | 到 | 触发 | 操作者 | 前置条件 | 事件 |
|---|---|---|---|---|---|
| — | OPEN | 锁桌：给空闲桌第一次入桌登记；可关联预约 / 拼团 | 店员 `ses.table.lock` | 桌位 IN_SERVICE 且没有未关闭的会话 | `TABLE_LOCKED` |
| OPEN | RELEASED | **自动释放**：最后一个玩家进入 CLOSED / CLOSED_WITH_DEBT / WRITTEN_OFF / REMOVED | 系统 | 没有 ACTIVE / QUOTED 的玩家 | `TABLE_RELEASED`（reason=ALL_CLOSED） |
| OPEN | RELEASED | 换桌 / 合桌后，本会话的玩家全部被移走 | 系统 | 同上 | `TABLE_RELEASED`（reason=MOVED_OUT） |

**没有强制释放**（2026-12-05 决定）：店员必须把剩余玩家逐个处理掉（结账、代结账转欠款、登记坏账或移除），最后一个处理完后自动释放。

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
  ON_SHELF --> RENTED: 登记租出（S12b）
  RENTED --> ON_SHELF: 取消 / 归还完好
  RENTED --> MAINTENANCE: 归还缺件或损坏
  RENTED --> RETIRED: 租借丢失
```

| 从 | 到 | 触发 | 操作者 | 前置条件 | 事件 |
|---|---|---|---|---|---|
| ON_SHELF | ON_TABLE | 扫盒子或从列表选择，登记到某桌 | 顾客（只能登记到自己已绑定的玩家所在的桌）；店员 `gam.placement.manage` | 目标桌有 OPEN 会话；扩展在本桌没有兼容的基础版时**只提示、不拒绝**（2026-12-06 确认，AC-09） | `GAME_PLACED` |
| TO_RESHELVE | ON_TABLE | 同上：另一桌直接拿去（R29） | 同上 | 同上；对应的归位工单自动取消 | `GAME_PLACED` |
| ON_TABLE | ON_TABLE | 改桌或修正桌号（R27） | 顾客或店员 | 目标桌有 OPEN 会话；旧记录结束（MOVED / CORRECTED），新建一条 | `GAME_MOVED` |
| ON_TABLE / TO_RESHELVE | ON_SHELF | 归位 | **只有店员** `gam.reshelve`（R30） | — | `GAME_RESHELVED` |
| ON_TABLE | TO_RESHELVE | 桌位释放时仍在桌上（R20） | 系统（订阅 `TABLE_RELEASED`） | — | `GAME_TO_RESHELVE` |
| ON_SHELF / TO_RESHELVE | INSPECTION | 送检（例如怀疑缺件） | 店员 `gam.copy.status` | — | `ASSET_STATE_CHANGED` |
| ON_SHELF / ON_TABLE / INSPECTION | MAINTENANCE | 送修 | 店员 `gam.copy.status` | 从 ON_TABLE 送修时结束在桌记录（`MAINTENANCE`）和桌上位置；自动开一条维修记录（S6） | `ASSET_STATE_CHANGED` |
| INSPECTION / MAINTENANCE | ON_SHELF | 检查通过或修复后上架 | 店员 `gam.copy.status` | 离开 MAINTENANCE 时自动结束维修记录；没有当前位置时回到归属货架层（S6） | `ASSET_STATE_CHANGED` |
| ON_SHELF / MAINTENANCE | RETIRED | 退役 | 店长 `gam.catalog.manage` | — | `ASSET_STATE_CHANGED` |

整桌换桌（来源会话因换桌移空而释放）时，ON_TABLE 不转 TO_RESHELVE，而是随桌移到目标桌（结束 `MOVED`、新记录挂到目标会话，发 `GAME_MOVED`）；部分玩家换桌时桌游不动（S6 默认值，见 open-questions）。

**RENTED 已租出**（S12b）：只经租借进出（§10e），状态接口不能改；已租出的库存不能登记在桌（`GAM_COPY_NOT_PLACEABLE`）、不能送检送修退役。租出时结束货架位置；取消或归还完好时回到归属货架层；归还缺件 / 损坏直接送修（自动开维修记录，不经 INSPECTION）；丢失退役。

## 5. 结账 `checkout`

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | OPEN | 发起结账（含 1 个或多个玩家），TXN 生成订单 | `CHECKOUT_REQUESTED` |
| OPEN | CANCELLED | 取消结账；订单作废 | `CHECKOUT_CANCELLED` |
| OPEN | COMPLETED | 订单付清（含改价免单使应付为 0） | `SEAT_CLOSED`（按桌位会话各一条） |

报价过期后重新报价：作废旧订单，生成新订单，结账本身仍为 OPEN。

## 6. 订单 `sales_order` 与支付 `payment`

| 对象 | 从 | 到 | 触发 | 事件 |
|---|---|---|---|---|
| 订单 | — | QUOTED 待支付 | 结账报价，带 `quote_expires_at` | `QUOTE_CREATED` |
| 订单 | — | OUTSTANDING 欠款 | 代结账转欠款（每个玩家一张，不过期） | `QUOTE_CREATED` |
| 订单 | — | WRITTEN_OFF 坏账 | 登记坏账；终态，不计入收入 | `QUOTE_CREATED` |
| 订单 | QUOTED | VOIDED 作废 | 取消结账，或过期重报 | `ORDER_VOIDED` |
| 订单 | QUOTED / OUTSTANDING | PAID | 已确认的支付金额达到应付金额 | `ORDER_PAID` |
| 订单 | PAID（及有付款的 OUTSTANDING / VOIDED） | 状态不变 | 退款：`refunded_fen` 累加；部分退 / 全退由 `refunded_fen` 与 `paid_fen` 推导，不另设状态（S5c） | `REFUND_ISSUED` |
| 支付 | — | INITIATED | 发起线上支付 | — |
| 支付 | INITIATED | CONFIRMED | 服务端验签回调，或主动查询确认 | `PAYMENT_CONFIRMED` |
| 支付 | INITIATED | FAILED / CLOSED | 超时关闭：结果页查询或定时任务 `txn.payment.sweep`（S28a）；平台收到的金额与支付记录不符时为 FAILED，并打开"支付金额不符"异常 | `PAYMENT_AMOUNT_MISMATCH`（仅金额不符） |
| 支付 | — | CONFIRMED | 店员登记线下收款或美团券 `txn.payment.offline` | `PAYMENT_CONFIRMED` |
| 支付 | — | CONFIRMED | 储值支付（顾客 C-07，或店员扫会员码），同一事务扣储值 | `PAYMENT_CONFIRMED` |
| 支付 | — | CONFIRMED | 核销团购券（channel VOUCHER，`txn.voucher.redeem`） | `VOUCHER_REDEEMED` |

- 已经有部分支付（例如储值已扣一部分）的订单不再过期。
- 报价过期之前发起、过期之后才回调成功的支付，照常入账。
- 过期且没有付款的报价不能收款（线下登记和顾客发起支付都 409），要先重新报价。
- 订单作废后才回调成功的支付照常入账，订单标记 `overpaid` 并发布 `PAYMENT_ON_VOID_ORDER`（退款在 S8）。
- 改价（打折、抹零、免单）在订单上加 ADJUSTMENT 行，不改原行；应付不低于已付，改价后应付 = 已付时订单 PAID。

## 7. 预约 `reservation`

| 从 | 到 | 触发 | 操作者 | 事件 |
|---|---|---|---|---|
| — | PENDING | 顾客创建预约且设置了押金（押金默认不收，不收时直接 CONFIRMED） | 顾客 | `RESERVATION_CREATED` |
| — | CONFIRMED | 顾客创建预约，不收押金 | 顾客 | `RESERVATION_CREATED` + `RESERVATION_CONFIRMED` |
| — | CONFIRMED | **店员代建预约**（电话预定）：填时间、人数、简短备注（不写电话号码等个人资料），可以指定桌位；不收押金 | 店员 `rsv.manage` | `RESERVATION_CREATED` + `RESERVATION_CONFIRMED` |
| PENDING | CONFIRMED | 押金付清（订阅 `ORDER_PAID`） | 系统 | `RESERVATION_CONFIRMED` |
| PENDING / CONFIRMED | CANCELLED | 顾客取消自己的；店员 `rsv.manage` 取消任何一条（填原因）。押金：未付作废；已付时顾客在开始前 `deposit_refund_hours` 以前取消全退、之后不退（没收），店员取消全退（S7a） | 顾客 / 店员 | `RESERVATION_CANCELLED` |
| PENDING | CANCELLED | 押金订单过期（或已到开始时间）仍未付；取消后才付清的押金自动全退 | 系统（每分钟） | `RESERVATION_CANCELLED` |
| CONFIRMED | ARRIVED | 入桌登记时关联了这条预约（只限今天的预约，可以是任何桌），与登记同一事务；之后押金原路退回 | 店员（S-02 登记） | `RESERVATION_ARRIVED` |
| CONFIRMED | NO_SHOW | 超过开始时间 `no_show_minutes`（默认 30）未到，释放预留，押金不退 | 系统（每分钟） | `RESERVATION_NO_SHOW` |

PENDING / CONFIRMED 时可以修改时间、时长、人数、想玩的桌游（本人或店员，乐观锁）；桌位和备注只有店员能改。

**预留桌位**（2026-12-06 决定，S7a 实现）：指定了桌位的有效预约，在开始前 `hold_before_minutes`（默认 60）到开始后 `no_show_minutes` 之间，桌况上把空闲的该桌显示为"已预定 19:00"（展示状态，由预约推导，桌位表不存）；同一张桌上有效预约的时段不能重叠。店员**仍可以给别的客人登记到这张桌**，但要二次确认（"此桌 19:00 已预定，确定继续？"）；预约的客人到店时，店员登记时关联这条预约（RSV-02）。

## 8. 拼团 `party`

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | OPEN | 发起拼团（发起人自动成为第一个成员） | `PARTY_CREATED` |
| OPEN | CONFIRMED | 成团：成员数达到最少人数时自动成团（2026-12-06 确认） | `PARTY_JOINED` + `PARTY_CONFIRMED` |
| CONFIRMED | OPEN | 有人退出后低于最少人数（S7b） | `PARTY_LEFT` + `PARTY_UNCONFIRMED` |
| OPEN / CONFIRMED | CANCELLED | 发起人取消；店员 `rsv.manage` 取消（填原因）；截止时仍 OPEN 自动取消并通知成员（2026-12-06 确认） | `PARTY_CANCELLED` |
| CONFIRMED | COMPLETED | 入桌登记时关联了这个拼团（只限今天的） | `PARTY_ARRIVED` |
| CONFIRMED | COMPLETED | 结束时间已过仍没有关联到店（arrived_table_session_id 为空，S7b 默认规则） | `PARTY_ENDED` |

- **满员不是状态**（S7b 校准）：成员数 = 最多人数时显示"已满"，不能再加入；有人退出又可加入。
- 截止时间 = 开始前 `party_deadline_minutes`（默认 120）；截止后不能加入、退出，只能取消。发起人不能退出，只能取消。

## 9. 工单 `service_ticket`

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | OPEN | 顾客呼叫、店员创建，或业务事件自动生成（例如归位） | `TICKET_CREATED` |
| OPEN | IN_PROGRESS | 店员领取，或店长指派 | `TICKET_CLAIMED` |
| IN_PROGRESS | OPEN | 店员放弃 | `TICKET_RELEASED` |
| IN_PROGRESS | IN_PROGRESS（换负责人） | 店长改派；接班时交班人的处理中工单转给接班人（S8b） | `TICKET_CLAIMED`（by=ASSIGN / HANDOVER） |
| IN_PROGRESS | DONE | 完成（教学、规则讲解可以填作品和人数，S8b）；归位工单在库存归位时自动完成 | `TICKET_COMPLETED` |
| OPEN / IN_PROGRESS | CANCELLED | 取消；归位工单在库存被别桌拿走时自动取消 | `TICKET_CANCELLED` |

## 10. 异常 `exception_case`

| 类型 | 何时打开 | 何时自动关闭 |
|---|---|---|
| DEBT 欠款 | `STAFF_CHECKOUT_DEBT` | 对应订单 `ORDER_PAID` |
| OVERTIME_SEAT 超时未结账 | 营业结束时仍有计费中的玩家（2026-12-06 确认：默认只在打烊时提醒；"计时超过 N 小时也提醒"做成可配置，默认关闭） | 玩家关闭 |
| RENTAL_OVERDUE 租借逾期 | 租借到期未还（定时任务转 OVERDUE，S12b） | 延期、归还、登记丢失 |
| DEVICE_OFFLINE 设备离线 | IoT 轨道 | 设备恢复 |
| REFUND_FAILED 退款失败 | 处理中的线上退款最后失败（S28e） | 不自动关闭；店员重新退款或线下处理后手工关闭 |

所有类型都可以由店员手工关闭（DISMISSED），需填原因。

"人数不符"不再由系统自动检测：玩家模型下，实际人数与玩家数不同时，店员直接加玩家或移除多余玩家。

## 10d. 交接班 `shift_handover`（S8b）

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | PENDING | 店员交班（快照未完成工单、打开的异常、没勾的检查项）；全店已有待接班时拒绝 `OPS_HANDOVER_PENDING` | `HANDOVER_CREATED` |
| PENDING | ACKNOWLEDGED | 另一位店员确认接班（不能接自己的 `OPS_HANDOVER_SELF`）；交班人的处理中工单转给接班人 | `HANDOVER_ACKNOWLEDGED` |
| PENDING | CANCELLED | 交班人撤回 | `HANDOVER_CANCELLED` |

## 10a. 会员卡 `membership`（S5b）

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | ACTIVE | 会员卡订单付清（续费从最后一张同产品卡到期次日开始） | `MEMBERSHIP_ACTIVATED` |
| ACTIVE | SUSPENDED | 店长停用，必须填原因 `mbr.product.manage` | `MEMBERSHIP_SUSPENDED` |
| SUSPENDED | ACTIVE | 店长恢复，必须填原因；有效期不顺延 | `MEMBERSHIP_RESUMED` |
| ACTIVE / SUSPENDED | REFUNDED | 会员卡订单第一笔退款成功（终态，不再用于计费） | `MEMBERSHIP_REFUNDED` |

- "已到期"不是状态：`valid_to_day` 早于营业日即视为到期，不能用于计费。
- 停用期间不能用于计费；已核销的不受影响。

## 10b. 点单、退款、团购券（S5c）

| 对象 | 从 | 到 | 触发 | 事件 |
|---|---|---|---|---|
| 点单 `pending_charge` | — | PENDING | 点挂到结账的商品 | `PRODUCT_ORDERED` |
| 点单 | PENDING | BILLED | 结账报价时并入订单 | — |
| 点单 | BILLED | PENDING | 订单作废（取消结账、重新报价） | — |
| 点单 | PENDING | CANCELLED | 店员取消，必须填原因 | `CHARGE_CANCELLED` |
| 退款 `refund` | — | SUCCEEDED | 线下、储值、团购券立即成功；微信退款先记 PENDING 并提交，再调平台（S32） | `REFUND_ISSUED` |
| 退款 | — | PENDING | 微信退款发起；已受理，或超时、报错等结果不明时保持（S28e、S32）。占用可退金额，不计入已退；充值订单此时就扣回本金和赠送，会员卡仍有效 | — |
| 退款 | PENDING | SUCCEEDED | 平台同步回复成功，或 `txn.refund.sweep` 查到成功：计入已退，会员卡订单终止会员卡 | `REFUND_ISSUED` |
| 退款 | PENDING | FAILED | 平台明确拒绝，或查到失败：释放可退金额，冲正恢复扣回的储值，打开"退款失败"异常 | `REFUND_FAILED` |
| 团购券核销 `voucher_redemption` | — | REDEEMED | 核销 | `VOUCHER_REDEEMED` |
| 团购券核销 | REDEEMED | REVERSED | 对这笔 VOUCHER 支付整张退款；券码可再次核销 | `VOUCHER_REVERSED` |

## 10c. 对账批次 `reconciliation_batch`（S5d）

| 从 | 到 | 触发 | 事件 |
|---|---|---|---|
| — | BALANCED 已平 | 新建对账，全部一致 | `RECONCILIATION_COMPLETED` |
| — | HAS_DIFF 有差异 | 新建对账，有金额不一致 / 只在对方 / 只在系统 | `RECONCILIATION_COMPLETED` |
| HAS_DIFF | RESOLVED 已处理 | 最后一条差异填写说明（`txn.reconcile`） | `RECONCILIATION_ITEM_RESOLVED` |

- 比对结果本身不改；处理只写 `resolved_at` 和说明。重新对账生成新批次，旧批次保留。

## 10e. 租借 `rental`（S12b）

| 从 | 到 | 触发 | 操作者 | 事件 |
|---|---|---|---|---|
| — | PENDING 待付押金 | 登记租出，配置了押金 | 店员 `gam.rental` | `RENTAL_CREATED` |
| — | ACTIVE 租借中 | 登记租出，不收押金 | 店员 `gam.rental` | `RENTAL_CREATED`、`RENTAL_STARTED` |
| PENDING | ACTIVE | 押金订单付清（订阅 `ORDER_PAID`）；到期从付清时刻起算 | 系统 | `RENTAL_STARTED` |
| PENDING | CANCELLED | 店员取消（填原因）；押金报价过期未付（定时任务） | 店员 / 系统 | `RENTAL_CANCELLED` |
| ACTIVE | OVERDUE | 到期时刻已过（定时任务每 5 分钟） | 系统 | `RENTAL_OVERDUE` |
| ACTIVE / OVERDUE | ACTIVE | 延期（总租期 ≤ 最长租期） | 店员 `gam.rental` | `RENTAL_EXTENDED` |
| ACTIVE / OVERDUE | RETURNED | 归还验收（完好 / 缺件 / 损坏） | 店员 `gam.rental` | `RENTAL_RETURNED` |
| ACTIVE / OVERDUE | LOST | 登记丢失（填原因） | 店长 `gam.catalog.manage` | `RENTAL_LOST` |

- 一盒库存同时只有一条未结束（PENDING / ACTIVE / OVERDUE）的租借：部分唯一索引。
- 押金：归还时原路全额退回；取消后才付清的自动全退；丢失时没收。费用（租金、逾期费、赔偿）归还时生成待付订单（OUTSTANDING，算欠款）。

## 11. 之后的切片

| 对象 | 状态 | 何时细化 |
|---|---|---|
| 租借 `rental` | 已细化，见 §10e | S12b ✓ |
| 等位 `waitlist_ticket` | — | ✕ 已取消（2026-12-07） |
