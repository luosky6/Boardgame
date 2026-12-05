# S5a 计费与结账 — 技术方案（plan）

> 状态：**已审核 v1（自审通过，待用户复核）** · 更新：2026-12-06
> 对应规格：[spec.md](spec.md)（已冻结 v1）

## 1. 涉及模块

| 模块 | 改动内容 | 对外新增的接口 / 事件 |
|---|---|---|
| TXN（新） | 价格版本、节假日、计费引擎（纯函数）、订单与订单行、支付与分摊、线下收款、线上支付（适配层）、回调验签与幂等、改价、欠款查询 | `txn.service`：`quote(...)`、`requote(...)`、`void_order(...)`、`create_debt_orders(...)`、`create_write_off_order(...)`、`has_outstanding_debt(user_id)`、`get_order(order_id)`；事件 `QUOTE_CREATED`、`ORDER_VOIDED`、`ORDER_PAID`、`PAYMENT_CONFIRMED`、`ORDER_ADJUSTED`、`PAYMENT_ON_VOID_ORDER`、`PAYMENT_AMOUNT_MISMATCH` |
| SES | 玩家新状态；结账单；发起 / 取消 / 重新报价；代结账转欠款、登记坏账；订阅 `ORDER_PAID` 关闭玩家并释放；绑定时检查欠款；QUOTED 玩家的操作限制；桌况和会话详情带上 QUOTED 玩家 | 事件 `CHECKOUT_REQUESTED`、`CHECKOUT_CANCELLED`、`QUOTE_RENEWED`、`SEAT_CLOSED`、`STAFF_CHECKOUT_DEBT`、`SEAT_WRITTEN_OFF` |
| STR | 门店加 `quote_hold_minutes`（默认 10），门店设置接口和后台表单同步 | 只读 |
| core | 无新权限点（S2 已预置 `txn.*`、`ses.checkout.*`）；配置加 `pay_provider`（mock / wechat）、`pay_mock_secret`、`pay_timeout_minutes`（默认 5） | — |

依赖方向（modules.md §2）：SES → TXN → STR；TXN 不 import SES。SES 的欠款检查写在 `ses/hooks.py`：`register_bind_check` 注册一个调用 `txn.service.has_outstanding_debt` 的检查。
`ORDER_PAID` → SES 关闭玩家走事件（outbox 分发器异步处理）；代结账、坏账、发起结账由 SES 在同一事务里同步调用 TXN。

## 2. 数据库

迁移（每个模块各自一个文件）：

| rev | 文件 | 内容 |
|---|---|---|
| 0007 | `20261206_txn_init.py` | `CREATE SCHEMA txn`，下列 TXN 表 |
| 0008 | `20261206_ses_checkout.py` | `seat.status` 新值；重建 `uq_seat_user_billing`（条件改为 `status IN ('ACTIVE','QUOTED')`）；`checkout`、`checkout_seat` |
| 0009 | `20261206_str_quote_hold.py` | `store.quote_hold_minutes int not null default 10`，CHECK 1~120 |

TXN 表（erd §5，S5a 用到的部分）：

| 表 | 要点 |
|---|---|
| `pricing_version` | store_id、version_no（同店递增）、name、config jsonb、status(DRAFT/PUBLISHED/RETIRED)、effective_from、effective_to、published_by、version。部分唯一 `(store_id, version_no)`；EXCLUDE 约束不用，重叠由发布时行锁 + 检查保证 |
| `holiday` | store_id、day(date)、day_type(WORKDAY/HOLIDAY)、note；唯一 (store_id, day) |
| `sales_order` | store_id、code（`O<营业日>-<4 位流水>`）、pay_code（22 位随机，唯一）、bill_to_user_id、source_type(CHECKOUT/SEAT_DEBT/WRITE_OFF)、source_id、status(QUOTED/OUTSTANDING/PAID/VOIDED/WRITTEN_OFF)、subtotal_fen、adjust_fen（≤0）、total_fen、paid_fen、quote_expires_at、voided_at、paid_at、overpaid（多收标记）、version。CHECK：total = subtotal + adjust ≥ 0；0 ≤ paid。索引 (bill_to_user_id, status)、(source_type, source_id) |
| `order_line` | order_id、kind(SEAT_TIME/ADJUSTMENT)、ref_type、ref_id、description、qty_minutes、amount_fen、snapshot jsonb、created_by。只追加 |
| `payment` | store_id、channel(WECHAT/CASH/OTHER_OFFLINE)、amount_fen(>0)、status(INITIATED/CONFIRMED/FAILED/CLOSED)、provider_txn_id、prepay jsonb（返回给客户端的参数，不含密钥）、payer_user_id、recorded_by、confirmed_at、expires_at、version。唯一 (channel, provider_txn_id) WHERE provider_txn_id 不为空；部分唯一 `(order_id) WHERE status='INITIATED'`（同一订单只有一笔进行中的线上支付，order_id 冗余存一份） |
| `payment_allocation` | payment_id、order_id、amount_fen；唯一 (payment_id, order_id) |

SES 表（erd §3）：

| 表 | 要点 |
|---|---|
| `checkout` | store_id、status(OPEN/CANCELLED/COMPLETED)、initiated_by、order_id（当前订单）、requested_at、completed_at、cancelled_at、version |
| `checkout_seat` | checkout_id、seat_id、end_override_at（实际离开时间，可空）、end_reason、active(bool)。部分唯一 `(seat_id) WHERE active`（R32：结账单取消或完成时置 false） |

`seat` 新增 `close_type` 值 PAID / DEBT / WRITTEN_OFF（已有 REMOVED）；CHECK 状态合法值。

## 3. API

| 方法 | 路径 | 调用方 | 权限 | 幂等 | 说明 |
|---|---|---|---|---|---|
| POST | `/api/v1/ses/checkouts` | 店员 | `ses.checkout.assist` | ✓ | `{seat_ids, end_overrides:[{seat_id, ended_at, reason}]}` → CheckoutOut（含订单） |
| GET | `/api/v1/ses/checkouts?status=OPEN` | 店员 | staff | — | S-07 列表 |
| GET | `/api/v1/ses/checkouts/{id}` | 店员 | staff | — | 结账单 + 订单详情 + 是否过期 |
| POST | `/api/v1/ses/checkouts/{id}/cancel` | 店员 | `ses.checkout.assist` | ✓ | |
| POST | `/api/v1/ses/checkouts/{id}/renew` | 店员 | `ses.checkout.assist` | ✓ | 过期重新报价 |
| POST | `/api/v1/ses/seats/debt` | 店长 | `ses.checkout.debt` | ✓ | `{seat_ids, ended_at, reason}` |
| POST | `/api/v1/ses/seats/write-off` | 店长 | `ses.checkout.write_off` | ✓ | 同上 |
| POST | `/api/v1/txn/orders/{id}/offline-payments` | 店员 | `txn.payment.offline` | ✓ | `{channel, amount_fen}` |
| POST | `/api/v1/txn/orders/{id}/adjust` | 店长 | `txn.discount` / `txn.waive` | ✓ | `{kind: DISCOUNT/ROUND_OFF/WAIVE, rate_pct?, amount_fen?, reason}`；折扣用整数百分比（90 = 9 折），不用浮点 |
| GET | `/api/v1/txn/orders/{id}` | 店员 | staff | — | 订单详情（行、支付） |
| GET | `/api/v1/txn/orders` | 店长 | `txn.finance.view` | — | 后台列表，按营业日、状态筛选，keyset 分页 |
| POST | `/api/v1/txn/debts/lookup` | 店员 | staff | — | `{text}` 会员码 → 用户简况 + 欠款订单 |
| GET | `/api/v1/txn/me/debts` | 顾客 | self | — | 我的欠款 |
| GET | `/api/v1/txn/pay/{pay_code}` | 已登录 | 登录 | — | C-07：订单公开视图（行只含访客编号、分钟、金额）；欠款订单只对欠款人可见，否则 404 |
| POST | `/api/v1/txn/pay/{pay_code}/wechat` | 已登录 | 登录 | ✓ | 发起线上支付 → `{payment_id, payload}` |
| GET | `/api/v1/txn/payments/{id}` | 已登录 | 本人 | — | C-08 轮询状态；超时未回调时主动查询一次 |
| POST | `/api/v1/txn/callbacks/wechat` | 支付平台 | 签名 | 天然幂等 | 回调入口 |
| POST | `/api/v1/_dev/txn/mock-pay/{payment_id}` | 小程序模拟适配器 | 登录，dev/test 环境才注册 | — | 构造签名回调，转调正式回调处理 |
| GET/POST | `/api/v1/txn/pricing-versions` | 店长 | `txn.pricing.manage` | ✓ | 列表 / 新建草稿 |
| PUT | `/api/v1/txn/pricing-versions/{id}` | 店长 | 同上 | ✓ | 改草稿（带 version） |
| POST | `/api/v1/txn/pricing-versions/{id}/publish` · `/retire` · `/copy` | 店长 | 同上 | ✓ | |
| GET/PUT | `/api/v1/txn/holidays?year=` | 店长 | 同上（GET staff） | ✓ | PUT 整年替换 |

## 4. 事件

payload 见 events.md（本切片补齐 TXN 一节和 SES 的结账事件）。SES 订阅 `ORDER_PAID`（consumer `ses.checkout`）：`source_type=CHECKOUT` 时关闭结账单里的玩家、完成结账单、检查释放；重复投递时结账单已 COMPLETED 则直接返回（幂等）。

## 5. 前端

| 终端 | 页面 / 组件 | 说明 |
|---|---|---|
| 小程序店员 | S-01 / S-03 | 选中玩家后"结账"按钮（全部 ACTIVE 时可用）；QUOTED 玩家显示"结账中"标记，点开去 S-07；SeatOps 加"代结账转欠款"（已绑定）、"登记坏账"（未绑定），时间选择 + 原因 |
| 小程序店员 | S-07 收款核销（替换占位页） | 无参数：进行中的结账单列表 + "扫会员码查欠款"；`?id=`：结账单详情——每人一行、合计、已付、未付、倒计时；线下收款（渠道 + 金额，默认填未付金额）、出示订单码（QrCode）、取消、重新报价、改价（有权限时） |
| 小程序店员 | S-02 / S-07 进入方式 | S-01 选中后点"结账"→ 确认弹窗（可给个别玩家填实际离开时间）→ 跳 S-07 详情 |
| 小程序顾客 | C-07 订单支付（新页面，`/p/<支付码>` 打开） | 明细、倒计时、"微信支付"；过期提示找店员；付款后进入 C-08 |
| 小程序顾客 | C-08 支付结果（新页面） | 轮询支付状态：处理中 / 成功 / 失败 |
| 小程序顾客 | C-11 我的 | 欠款卡片（金额、去补缴 → C-07） |
| 后台 | M-06 规则配置中心：价格版本、节假日日历 | 版本列表；草稿编辑：日类型 × 桌型单价表、起步、取整、宽限、封顶、加班；发布（选生效时间）；复制；节假日按年编辑 |
| 后台 | M-08 财务：订单 | 列表、详情（行、支付、改价记录） |

金额输入：前端把"12.50"这样的字符串按字符串规则转成整数分（`yuanToFen`，单元测试），不经过浮点。`/p/<支付码>` 由 nginx 转到 `/m/#/customer/C07Pay/index?code=`，扫码路由 `parseScan` 加 `p`。

## 6. 适配层

| 能力 | 后端 | 小程序 |
|---|---|---|
| 支付 | `txn/adapters/pay.py`：`PayProvider` 接口（`create(payment) → payload`、`verify(headers, body) → Notification`、`query(payment)`）；`MockPayProvider` 用 HMAC-SHA256（`pay_mock_secret`）签名；`WechatPayProvider` 只留桩（调用即抛"未配置"），接手方实现 | `adapters/pay`：mock 在"成功"时调 `/api/v1/_dev/txn/mock-pay/{payment_id}`；weapp 调 `Taro.requestPayment` |
| 扫码 | 已有 | S-07 扫会员码查欠款复用 `scan.scan()` |

## 7. 测试策略

- **计费引擎**：纯函数表驱动测试（S5a-AC-01），覆盖每个分支；`Fraction` 精度；不满起步 / 宽限边界 / 取整到块 / 跨桌型封顶 / 不封顶桌型 / 跨打烊加班（每小时 / 固定）/ 不营业日 / 节假日覆盖 / 切日前后。
- **服务测试**：S5a-AC-02~05、07~13；欠款绑定拦截（店员、顾客两条路）；QUOTED 玩家的操作限制；释放。
- **并发**：S5a-AC-06（回调并发重放，`asyncio.gather` 多个连接）、S5a-AC-12（两个店员同时结账）。
- **API**：路由权限表（`tests/api/test_routes.py`）更新；幂等重放。
- **前端单元**：`yuanToFen`、`fenText`、倒计时文案、`parseScan` 的 `/p/`。
- **冒烟**：登记 → 结账 → 线下收款 → 释放；登记 → 结账 → 顾客扫订单码 → 模拟支付 → 玩家关闭。

## 8. 风险与备选

- **ORDER_PAID 异步关闭玩家**：店员端最多延迟到分发器下一次处理（提交后立即唤醒，通常 < 1 秒）。S-07 付清后轮询结账单状态直到 COMPLETED。备选：TXN 同步回调 SES（会形成 TXN → SES 依赖，不采用）。
- **价格配置写在 jsonb**：用 Pydantic 模型严格校验（`extra="forbid"`、整数分、Strict），读出时再校验一次；结构变化时提升 `schema_version`。
- **种子数据的价格**：需要一个可用的价格版本才能演示结账。种子里放一个名为"演示价格（上线前请重新配置）"的版本，金额取整十，不当作真实价格（billing-rules 规定文档和业务代码里不写示例价格；种子属于演示数据）。记入 open-questions。
