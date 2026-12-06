# S7a 预约 — 规格（spec）

> 状态：**已冻结 v1（自审通过，待用户复核；实现时校准 §4.1、§5、§6）** · 更新：2026-12-06
> 需求 ID：RSV-01（创建 / 修改 / 取消、店员代建、指定桌位）、RSV-02（到店关联）、RSV-03（状态机与爽约）、RSV-04（预留桌位、超时自动取消、预约押金） · 覆盖 AC：AC-14（预约部分）、AC-27（预约部分）
> 依赖切片：S4（入桌登记）、S5a~S5c（订单、支付、退款） · 规则来源：[state-machines.md](../../domain/state-machines.md) §1、§7，[billing-rules.md](../../domain/billing-rules.md) §6、§8，[permissions.md](../../domain/permissions.md) RSV，[information-architecture.md](../../ui/information-architecture.md) C-10、S-01、S-02、S-09、S-10
> S7 拆成 S7a（预约）和 S7b（拼团：发起、加入、大厅、分享、成团提醒），各自完成后推送。

## 1. 目标

- 顾客在 C-10"组局 · 预约"创建、修改、取消自己的预约（时段、人数、时长、想玩的桌游）；有欠款不能创建（AC-27）。
- 店员在 S-10 代客人建预约（电话预定），可以指定桌位；也可以修改、取消。
- 指定了桌位的预约在桌况上把空闲桌显示为"已预定 19:00"；店员给别的客人登记到这张桌要二次确认（预留桌位）。
- 客人到店，店员在 S-02 入桌登记时关联预约 → 预约变为已到店。超过预约时间 N 分钟未到自动标记爽约、释放预留。
- 预约押金可配置，**默认不收**；收押金时预约先待支付，付清后确认；按规则退还或不退。

## 2. 非目标

- 拼团（S7b）；候补、等位（S12）；联合预约 / 自动分桌（RSV-10 暂缓）。
- 押金按日期、桌型分别配置：本切片只有全店一个金额（0 = 不收），见 open-questions。
- 预约提醒的订阅消息（S7b 与成团提醒一起做通知适配器）。

## 3. 角色与入口

| 角色 | 终端 | 操作 |
|---|---|---|
| 顾客 | C-10 预约分页 | 新建（日期、开始时间、时长、人数、备注想玩的桌游）；我的预约列表；修改、取消；待支付押金去 C-07 支付 |
| 店员 | S-09 → S-10 预约管理 | 按日期看预约；代建（时间、人数、时长、可选桌位、简短备注；可扫会员码关联顾客）；修改（含指定 / 更换桌位）；取消 |
| 店员 | S-01 桌况 | 空闲桌显示"已预定 HH:MM · N 人" |
| 店员 | S-02 入桌登记 | 列出今天待到店的预约供关联；登记到被预留的桌且没有关联该预约时，弹二次确认 |
| 店长 | 后台 M-06 · 预约 | 预约设置（见 §4.6） |

## 4. 行为

### 4.1 创建

- 顾客：开始时间在未来、不超过 `max_days_ahead` 天；开始和结束都在当天营业时间内；人数 1~`max_party_size`；时长 `min_minutes`~`max_minutes`；同时有效的预约不超过 `max_active_per_user` 条；有欠款拒绝 `RSV_DEBT_OUTSTANDING`。想玩的桌游最多 5 个（作品 ID，须存在且上架）。
  - 押金 `deposit_fen = 0`：直接 CONFIRMED，发 `RESERVATION_CREATED` + `RESERVATION_CONFIRMED`。
  - 押金 > 0：PENDING，TXN 生成押金订单（来源 RSV_DEPOSIT，付款人是预约人，报价保留时长同其他订单，不能用储值付），返回支付码。
- 店员（`rsv.manage`）代建：直接 CONFIRMED，不收押金；可以指定 `held_table_id`；可以用会员码关联顾客，否则不关联用户；备注最多 64 字（提示不要写电话等个人资料）。营业时间、提前天数同样校验；不受每人条数限制。

### 4.2 预留桌位

- 只有店员能指定桌位。同一张桌上两条有效（PENDING / CONFIRMED）预约的时段 `[start, end)` 不能重叠 → 409 `RSV_TABLE_TAKEN`。桌位停用时不能指定。
- 预留生效窗口：`start_at − hold_before_minutes` 到 `start_at + no_show_minutes`。窗口内且桌位空闲时，S-01 显示"已预定"。
- 入桌登记到窗口内被预留的桌、且没有关联这条预约：409 `SES_TABLE_HELD`（带预约时间和人数）；请求带 `confirm_held=true` 后照常登记，预约不受影响（客人到了可以换桌）。

### 4.3 到店（RSV-02）

- S-02 登记时可选一条今天的 CONFIRMED 预约 `reservation_id`；登记成功的同一事务里预约 → ARRIVED，记录桌位会话，发 `RESERVATION_ARRIVED`。已到店 / 已取消 / 爽约的预约不能再关联 → 409 `RSV_NOT_ARRIVABLE`。可以关联到任何桌（不要求是预留的那张）。
- 押金：到店后押金原路退回（默认值，见 open-questions：等价于在结账中抵扣，避免把押金和结账单绑在一起）。由 RSV 订阅自己的 `RESERVATION_ARRIVED` 异步发起退款。

### 4.4 取消与爽约

- 顾客取消自己的 PENDING / CONFIRMED 预约；店员 `rsv.manage` 可取消任何一条（填原因）。
- 押金：
  - 未付（PENDING）：作废押金订单；正在手机上支付时拒绝 `TXN_PAYMENT_IN_PROGRESS`。
  - 已付：顾客在开始前 `deposit_refund_hours` 小时以前取消 → 全额退还；之后取消 → 不退（押金转为收入）。店员取消一律全额退还。
- 定时任务（每分钟）：
  - CONFIRMED 且 `start_at + no_show_minutes` 已过 → NO_SHOW，释放预留，押金不退，发 `RESERVATION_NO_SHOW`。
  - PENDING 且押金订单已过期未付 → CANCELLED（原因"押金未支付"）。
- 押金订单付清（订阅 `ORDER_PAID`）：PENDING → CONFIRMED；若预约已取消 / 过期 → 自动全额退还。

### 4.5 修改

- PENDING / CONFIRMED 可以改时间、时长、人数、想玩的桌游；店员还能改备注、桌位。乐观锁 `version`。校验同创建。押金不因修改变化。

### 4.6 设置（配置 `rsv.settings`，后台 M-06）

| 键 | 默认 | 说明 |
|---|---|---|
| `max_days_ahead` | 14 | 最多提前几天 |
| `min_minutes` / `max_minutes` / `default_minutes` | 60 / 480 / 180 | 时长 |
| `max_party_size` | 20 | 人数上限 |
| `max_active_per_user` | 3 | 顾客同时有效的预约数 |
| `hold_before_minutes` | 60 | 开始前多久开始显示"已预定" |
| `no_show_minutes` | 30 | 超过开始时间多久算爽约 |
| `deposit_fen` | 0 | 押金（0 = 不收） |
| `deposit_refund_hours` | 2 | 开始前多少小时以前取消全额退 |

### 4.7 收入口径

- 押金订单付款计入"收款"，不计经营收入；被没收（迟取消、爽约）时，在没收当天按"已付 − 已退"计入经营收入（日报新增"押金没收"列）。

## 5. 接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/rsv/settings` | 登录 | 预约设置（顾客端校验提示用） |
| PUT | `/rsv/settings` | `plt.config.manage`（店长） | 修改设置 |
| POST | `/rsv/reservations` | 登录 | 顾客创建 |
| GET | `/rsv/me/reservations` | 登录 | 我的预约（有效的 + 最近 30 天） |
| POST | `/rsv/reservations/{id}/cancel` | 本人或 `rsv.manage` | 取消 |
| PATCH | `/rsv/reservations/{id}` | 本人或 `rsv.manage` | 修改 |
| POST | `/rsv/staff/reservations` | `rsv.manage` | 代建 |
| GET | `/rsv/reservations?day=` | `rsv.manage` | 某营业日的预约 |
| GET | `/rsv/arrivals` | `ses.seat.add` | 今天待到店的预约（S-02） |
| — | SES `POST /ses/tables/{id}/players` | — | body 增加 `reservation_id`、`confirm_held` |
| — | SES `GET /ses/board` | — | 每张桌增加 `held`（预约 ID、开始时间、人数） |

## 6. 数据

- 新 schema `rsv`，表 `reservation`（见 erd §7）：store_id、user_id（可空：电话预定未关联顾客）、start_at、end_at、party_size、wish_title_ids、held_table_id、note、status、deposit_fen、deposit_order_id、cancel_reason、cancelled_by、arrived_table_session_id、status_at、created_by、created_at、version。索引 (store_id, start_at)、(held_table_id) WHERE 有效。
- TXN：订单来源加 `RSV_DEPOSIT`、订单行类型加 `DEPOSIT`；`sales_order` 加 `forfeited_at`（押金没收时刻）。迁移 0016 `txn_deposit`、0017 `rsv_init`。

## 7. 事件

`RESERVATION_CREATED` / `_CONFIRMED` / `_CANCELLED` / `_ARRIVED` / `_NO_SHOW`（payload：reservation_id、start_at、party_size、held_table_id；不含用户资料）。

## 8. 验收用例

| ID | 用例 | 期望 |
|---|---|---|
| S7a-AC-01 | 顾客创建（不收押金）；超出提前天数 / 营业时间 / 条数上限；有欠款 | 第一个 CONFIRMED；其余拒绝（AC-27） |
| S7a-AC-02 | 店员代建并指定桌位；同桌时段重叠再指定 | 第一个成功；第二个 409 |
| S7a-AC-03 | 桌况：预留窗口内空闲桌显示已预定；窗口外不显示 | 正确 |
| S7a-AC-04 | 登记到被预留的桌：不关联预约 / 带确认 / 关联该预约 | 409 / 成功且预约不变 / 成功且预约 ARRIVED |
| S7a-AC-05 | 关联已取消的预约；重复关联 | 409 |
| S7a-AC-06 | 超时未到 | 定时任务后 NO_SHOW，桌况不再显示已预定 |
| S7a-AC-07 | 收押金：创建 → PENDING + 订单；支付 → CONFIRMED | 状态与订单一致 |
| S7a-AC-08 | 收押金：提前取消 / 临近取消 / 爽约 / 店员取消 / 到店 | 全退 / 不退并计入没收 / 不退 / 全退 / 全退 |
| S7a-AC-09 | 押金未付过期；取消后才付清 | 预约 CANCELLED；付清后自动全退 |
| S7a-AC-10 | 顾客改别人的预约；顾客指定桌位 | 403 / 字段被拒绝 |
| S7a-AC-11 | 收入日报：没收的押金计入"押金没收"和经营收入；押金收款不计经营收入 | 正确 |

## 9. 隐私与审计

- 店员看到的预约只显示顾客昵称和会员编号；电话预定只有备注，备注提示不要写个人资料。
- 店员代建、修改、取消写审计；顾客自己的操作只发事件。
