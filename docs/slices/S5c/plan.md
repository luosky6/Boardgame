# S5c 点单、团购券与退款 — 技术方案（plan）

> 状态：**已审核 v1（自审通过，待用户复核）** · 更新：2026-12-06
> 对应规格：[spec.md](spec.md)（已冻结 v1）

## 1. 涉及模块

| 模块 | 改动 | 对外新增 |
|---|---|---|
| TXN | 商品目录、待结账点单、商品订单、报价带点单与会员商品折扣、储值范围、团购券、退款 | `txn.service`：`list_catalog`、`place_product_order(seat, user, items, actor)`、`seat_charges(seat_ids)`、`has_pending_charges(seat_id)`；事件 `PRODUCT_ORDERED`、`CHARGE_CANCELLED`、`VOUCHER_REDEEMED`、`VOUCHER_REVERSED`、`REFUND_ISSUED` |
| MBR | 商品折扣查询、会员卡退款、储值退回 / 充值退款 | `product_discount_for(user, day, for_others)`、`refund_membership(order_id)`、`membership_refund_quote(order_id, paid)`、`wallet_refund_payment(payment_id, amount, refund_id)`、`topup_refund_quote(user, order_id)`、`refund_topup(user, order_id, amount, refund_id)` |
| SES | 点单入口（校验玩家）、移除玩家前检查点单 | 路由 `POST /api/v1/ses/product-orders`、`GET /api/v1/ses/seats/{id}/charges` |

依赖方向不变：SES → TXN → MBR。点单接口放在 SES，因为"玩家是否计费中、是否属于这个顾客"只有 SES 知道；SES 校验后调 TXN。

## 2. 数据库

迁移 0013 `20261206_txn_catalog.py`（txn）、0014 无（MBR 不改表结构：REFUNDED、REFUND 已在约束里）。

| 表 | 要点 |
|---|---|
| `product_category` | store_id、name、sort、pay_timing(AT_CHECKOUT/IMMEDIATE)、wallet_allowed、member_discount_allowed、wallet_discount_allowed、active、version |
| `product` | store_id、category_id(FK)、code（同店唯一）、name、price_fen > 0、status(ON_SALE/OFF_SALE)、sort、description、version |
| `pending_charge` | store_id、seat_id、user_id（点单的顾客，可空）、product_id、name、unit_price_fen、qty(1~99)、category 规则快照(jsonb)、status(PENDING/BILLED/CANCELLED)、order_id、created_at、created_by、cancelled_at、cancelled_by、cancel_reason；索引 (seat_id, status) |
| `voucher_type` | store_id、platform、name、kind(FIXED_AMOUNT/HOURS)、face_fen、hours、settle_price_fen ≥ 0、active、version；CHECK kind 与字段对应 |
| `voucher_redemption` | store_id、voucher_type_id、platform、code、order_id、payment_id(唯一)、seat_id、amount_fen、settle_price_fen、status(REDEEMED/REVERSED)、created_at、created_by、reversed_at；**唯一 (store_id, platform, code) WHERE status='REDEEMED'** |
| `refund` | store_id、order_id、payment_id、channel、amount_fen > 0、status(PENDING/SUCCEEDED/FAILED)、line_ids(jsonb)、reason、provider_refund_id、created_at、created_by、completed_at |

`sales_order`：source_type 加 PRODUCT；加 `refunded_fen`（默认 0，CHECK 0 ≤ refunded_fen ≤ paid_fen）。`order_line.kind` 加 PRODUCT（正）、MEMBER_DISCOUNT（负）。`payment.channel` 加 VOUCHER。

## 3. API

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/api/v1/txn/catalog` | 登录 | 在用分类 + 在售商品 |
| GET/POST | `/api/v1/txn/admin/product-categories`、PUT `/{id}` | `txn.pricing.manage` | 分类 |
| GET/POST | `/api/v1/txn/admin/products`、PUT `/{id}` | 同上 | 商品 |
| GET/POST | `/api/v1/txn/admin/voucher-types`、PUT `/{id}` | 同上 | 团购券类型 |
| POST | `/api/v1/ses/product-orders` | 登录（店员需带 seat_id） | `{items, seat_id?}` → `{charges, order?}` |
| GET | `/api/v1/ses/me/charges` | 顾客 | 自己玩家的 PENDING 点单（C-06） |
| GET | `/api/v1/ses/seats/{id}/charges` | staff | 玩家的 PENDING 点单 |
| POST | `/api/v1/txn/charges/{id}/cancel` | `txn.payment.offline` | `{reason}` |
| GET | `/api/v1/txn/voucher-types` | `txn.voucher.redeem` | 在用券类型（S-07） |
| POST | `/api/v1/txn/orders/{id}/vouchers` | `txn.voucher.redeem` | `{voucher_type_id, code, seat_id?}` → OrderOut |
| GET | `/api/v1/txn/orders/{id}/refund-options` | `txn.refund` | 每笔可退支付：未退金额、参考金额、说明 |
| POST | `/api/v1/txn/orders/{id}/refunds` | `txn.refund` | `{payment_id, amount_fen, reason, line_ids?}` → OrderOut |

`OrderOut` 加 `refunded_fen`、`refunds[]`、`wallet_allowed`（储值能付的上限 > 0）；`PayOrderOut` 的 `wallet_allowed` 同时考虑分类规则。写接口都走幂等键。

## 4. 关键实现

- **报价带点单**（`orders._time_order`）：`_seat_lines` 之后按玩家追加 PRODUCT 行（ref_type=CHARGE），再按玩家追加 MEMBER_DISCOUNT 行（benefits 新函数 `product_discounts(seats, payer)` 调 MBR）；创建订单后把点单置 BILLED。`void_order` 把 `order_id` 等于它的点单置回 PENDING。
- **储值范围**：`discountable_fen` 加上允许储值折扣的商品净额（行快照里有分类规则）；新函数 `wallet_cap(order)`；`pay_with_wallet` 传 `plain = cap − E`，cap ≤ 0 时 409 `TXN_WALLET_NOT_ALLOWED`。
- **团购券**：锁订单 → 校验 → 写 VOUCHER 支付 + 核销记录（唯一索引兜底并发，IntegrityError → 409）→ `apply_payment`。
- **退款**（新文件 `txn/service/refunds.py`）：锁订单 → 校验 → 写 refund(PENDING) → 按渠道执行（适配层 / MBR / 撤销核销）→ 成功则 SUCCEEDED、`order.refunded_fen += amount`、来源特殊处理（MEMBERSHIP → `mbr.refund_membership`；TOPUP → `mbr.refund_topup` 在执行前调用，失败整体回滚）。支付适配层加 `refund(payment_id, refund_id, amount, total)`，模拟实现返回成功。
- **MBR 储值退回**：找 `pay:<payment_id>` 的 SPEND 流水，按本金 / 赠送比例拆分退款金额（本金 = round(amount × p ÷ (p+b))），幂等键 `refund:<refund_id>`。

## 5. 前端

| 终端 | 页面 | 说明 |
|---|---|---|
| 小程序 | C-09 点单（新，顾客分包） | 分类标签 + 商品列表 + 购物车；`?seat=` 时为店员代点（店员分包页面复用同一组件 `ProductPicker`） |
| 小程序 | C-06 | "我的点单"列表 + "点单"按钮 |
| 小程序 | S-03 / SeatOps | 玩家操作加"点单""点单记录（可取消）" |
| 小程序 | OrderPanel | 订单行显示商品；"核销团购券"（弹层：类型、券码、HOURS 选玩家）；"退款"（有权限，选支付、金额默认参考金额、原因） |
| 后台 | M-06 | 新分页"商品"（分类表 + 商品表）、"团购券" |
| 后台 | M-08 | 订单详情加退款记录与"退款"按钮 |

## 6. 测试策略

- 服务：S5c-AC-01~15 各一条；点单幂等重放；移除有点单的玩家 409。
- 并发：S5c-AC-15 两个退款；券码并发核销。
- 路由权限表；前端单元（购物车合计）。
- 冒烟：顾客在桌 C-09 点挂到结账的饮料 → 店员结账含该行 → 线下收款；店长对该订单部分退款（API）。

## 7. 风险

- 点单接口在 SES、点单表在 TXN：SES 只传玩家 ID 和用户 ID，TXN 不回读 SES。
- 微信退款在正式实现中是异步的：refund 表已有 PENDING 状态，接手方补通知入口（列入真机清单）。
