# S5b 会员与储值 — 技术方案（plan）

> 状态：**已审核 v1（自审通过，待用户复核）** · 更新：2026-12-06
> 对应规格：[spec.md](spec.md)（已冻结 v1）

## 1. 涉及模块

| 模块 | 改动内容 | 对外新增的接口 / 事件 |
|---|---|---|
| MBR（新） | 会员产品、权益版本、会员卡、核销、储值账户与账本、学生资格；储值规则配置 | `mbr.service`：`prepare_membership_purchase`、`prepare_topup`、`activate_from_order`、`credit_topup`、`benefits_for(user_id, day)`、`redemption_counts(ids, day)`、`record_redemptions`、`wallet_balance`、`wallet_debit`、`wallet_settings`、`customer_panel`；事件见 spec §5 |
| TXN | 会员卡 / 充值订单；计费引擎加会员权益阶段；报价选卡；储值价；储值支付（顾客、店员）；付清时同步调用 MBR；会员价按谁算配置 | `quote(..., payer_user_id=None)`；`ORDER_PAID` payload 加 `bill_to_user_id` |
| SES | 发起结账可带付款人会员码（PAYER 模式），转给 TXN | — |
| core | 无新权限点（S2 已预置 `mbr.*`） | — |

依赖方向（modules.md §2）：SES → TXN → MBR → IAM、PLT。MBR 不 import TXN：付清后的开通、入账、核销由 TXN 在同一事务里同步调用 MBR（不走事件，保证"付清 ⇔ 开通"原子）。

## 2. 数据库

迁移 0010 `20261206_mbr_init.py`（`CREATE SCHEMA mbr`）、0011 `20261206_txn_member.py`（TXN 的 CHECK 约束放宽：来源、行类型、渠道新值）。

| 表 | 要点 |
|---|---|
| `membership_product` | store_id、code（同店唯一）、name、price_fen ≥ 0、status(ON_SALE/OFF_SALE)、sort、description、current_version_no、version |
| `benefit_version` | product_id、version_no、config jsonb（`BenefitConfig`，Pydantic 严格校验）、created_by、created_at；唯一 (product_id, version_no)；只追加 |
| `membership` | store_id、user_id、product_id、benefit_version_id、valid_from_day、valid_to_day（date，CHECK from ≤ to）、status(ACTIVE/SUSPENDED/REFUNDED)、source_order_id（唯一）、suspended_reason、version；索引 (user_id, valid_to_day) |
| `entitlement_redemption` | membership_id、order_id、seat_id、business_day、amount_fen ≥ 0、created_at；唯一 (membership_id, order_id, seat_id)；只追加（撤销在 S5c 退款时加 reversed_by） |
| `wallet_account` | store_id、user_id、principal_fen ≥ 0、bonus_fen ≥ 0、version；唯一 (store_id, user_id) |
| `wallet_ledger` | account_id、type(TOPUP/BONUS/SPEND/REFUND/REVERSAL)、bucket(PRINCIPAL/BONUS)、amount_fen（带符号，≠ 0）、balance_after_fen、ref_type、ref_id、idempotency_key、reason、created_by、created_at；唯一 (idempotency_key, bucket)；只追加 |
| `student_verification` | store_id、user_id、valid_to（date）、verified_by、created_at、revoked_at、revoked_by、revoke_reason；索引 (user_id, created_at) |

TXN：`sales_order.source_type` 加 MEMBERSHIP / TOPUP；`order_line.kind` 加 MEMBERSHIP / TOPUP / REDEMPTION / WALLET_DISCOUNT；`payment.channel` 加 WALLET。已有约束按名称替换。

配置（`plt.config_version`）：

| key | 值 | 种子默认 |
|---|---|---|
| `mbr.wallet` | `{tiers:[{amount_fen, bonus_fen}], allow_custom, custom_min_fen, custom_max_fen, pay_discount_pct, deduct_order}` | 演示档位（虚构）：100 送 0、300 送 30、500 送 80；不允许自定义；储值折扣 100（不打折）；PROPORTIONAL |
| `txn.member_pricing` | `{identity: SEAT_USER/PAYER}` | SEAT_USER |

## 3. API

| 方法 | 路径 | 调用方 | 权限 | 幂等 | 说明 |
|---|---|---|---|---|---|
| GET | `/api/v1/mbr/products` | 已登录 | 登录 | — | 在售产品 + 当前权益摘要 |
| GET | `/api/v1/mbr/wallet-settings` | 已登录 | 登录 | — | 充值档位、是否允许自定义 |
| GET | `/api/v1/mbr/me` | 顾客 | self | — | 会员卡（含今日已用次数）、余额、学生资格 |
| GET | `/api/v1/mbr/me/ledger` | 顾客 | self | — | 储值流水（keyset 分页） |
| POST | `/api/v1/mbr/customers/lookup` | 店员 | staff | — | `{text}` 会员码 → 顾客面板（会员卡、余额、学生资格） |
| POST | `/api/v1/mbr/students/verify` | 店员 | `mbr.student.verify` | ✓ | `{user_id, valid_to}`（user_id 来自刚才的 lookup） |
| POST | `/api/v1/mbr/students/{id}/revoke` | 店员 | `mbr.student.verify` | ✓ | `{reason}` |
| GET/POST | `/api/v1/mbr/admin/products` | 店长 | `mbr.product.manage` | ✓ | 列表（含停售）/ 新建（带首个权益版本） |
| PUT | `/api/v1/mbr/admin/products/{id}` | 店长 | 同上 | ✓ | 名称、售价、状态、排序、说明（带 version） |
| GET/POST | `/api/v1/mbr/admin/products/{id}/benefits` | 店长 | 同上 | ✓ | 权益版本列表 / 新建版本 |
| GET/PUT | `/api/v1/mbr/admin/wallet-settings` | 店长 | 同上 | ✓ | 储值规则 |
| GET | `/api/v1/mbr/admin/users/{code}` | 店长 | `mbr.product.manage` 或 `mbr.wallet.adjust` | — | M-07：按用户编号（U000001）查 |
| GET | `/api/v1/mbr/admin/users/{user_id}/ledger` | 店长 | 同上 | — | 流水 |
| POST | `/api/v1/mbr/admin/memberships/{id}/suspend` · `/resume` | 店长 | `mbr.product.manage` | ✓ | `{reason}` |
| POST | `/api/v1/mbr/admin/users/{user_id}/wallet-adjust` | 店长 | `mbr.wallet.adjust` | ✓ | `{bucket, amount_fen, reason}` |
| POST | `/api/v1/txn/membership-orders` | 顾客 / 店员 | 登录；替别人下单需 `txn.payment.offline` | ✓ | `{product_id, user_id?}` → OrderOut |
| POST | `/api/v1/txn/topup-orders` | 顾客 / 店员 | 同上 | ✓ | `{amount_fen, user_id?}` → OrderOut |
| POST | `/api/v1/txn/pay/{pay_code}/wallet` | 顾客 | 登录 | ✓ | 用自己的储值支付 → PayOrderOut |
| POST | `/api/v1/txn/orders/{id}/wallet-payments` | 店员 | `txn.payment.offline` | ✓ | `{text}` 顾客动态会员码 → OrderOut |
| GET | `/api/v1/txn/users/{user_id}/debts` | 店长 | `txn.finance.view` | — | M-07 查看欠款 |
| GET/PUT | `/api/v1/txn/member-pricing` | 店长 | `txn.pricing.manage` | ✓ | 会员价按谁算 |
| POST | `/api/v1/ses/checkouts` | 店员 | 已有 | ✓ | 加可选 `payer_text`（付款人会员码，PAYER 模式才使用） |

`OrderOut`、`PayOrderOut` 加 `wallet_price_fen`（储值支付时应付，无折扣时等于未付金额）、`wallet_discountable_fen`；`PayOrderOut` 加 `wallet_allowed`、`my_wallet_fen`（打开者自己的余额）。

## 4. 计费引擎的会员权益阶段

`txn/pricing.py` 新增纯函数 `benefit_amount(fee: SeatFee, rules: BenefitRules, day_type) -> int`：

- `SeatFee` 已有各段的 `minutes`、`hourly_fen`、`normal_fee`（封顶后）、`overtime_fen`。正常部分按 `minutes × hourly_fen` 占比分配到各段（Fraction）；每段乘以该段规则的优惠比例；加班部分按最后一段规则（`include_overtime` 时）；合计 `_round` 一次；不超过该玩家时长费。
- `BenefitRules` 是 TXN 自己的数据类（由 MBR 的 `BenefitConfig` 转来，TXN 不 import MBR 的模型）。

报价时（`orders._create_order`）：先算每个玩家的原价，再按 spec §4.5 选卡：MBR 提供 `benefits_for(user_id, business_day)` → `[MemberBenefit(membership_id, valid_to_day, rules, daily_limit, discount_for_others, stackable)]`、`redemption_counts(membership_ids, day)`。订单内按玩家顺序累计次数。

## 5. 储值支付流程（TXN `pay.wallet_pay`）

```
锁订单（FOR UPDATE）→ 校验可支付、未过期、来源允许
→ 计算可打折部分 E（spec §4.6）→ mbr.wallet_debit_plan(user, E, rest, pct) 锁账户并算出 C、D、折扣
→ 写 WALLET_DISCOUNT 行（有折扣时）、WALLET 支付（CONFIRMED）、分摊
→ mbr.wallet_debit(user, D, ref=payment, key=pay:<payment_id>) 写 SPEND 流水
→ apply_payment（付清则 _mark_paid → MBR 开通 / 入账 / 核销）
```

接口外层用幂等键（相同请求返回第一次结果）；内层账本幂等键防止重复扣款。

## 6. 前端

| 终端 | 页面 / 组件 | 说明 |
|---|---|---|
| 小程序顾客 | C-12 会员中心（新） | 产品卡片（权益摘要、有效天数、是否需学生资格）、购买 → C-07；充值档位 → C-07；学生资格状态 |
| 小程序顾客 | C-11 我的 | 会员卡列表、余额卡片（本金 / 赠送）→ 流水页（C-11 内的弹层）；"会员中心"入口 |
| 小程序顾客 | C-07 | 储值支付按钮：显示储值价和余额；余额不足时提示部分支付 |
| 小程序店员 | S-07 | 新增"顾客"入口：扫会员码 → 顾客面板（会员卡、余额、学生资格 → 核验 / 撤销、代下会员卡 / 充值订单）；OrderPanel 加"扫码扣储值"、显示储值价 |
| 小程序店员 | S-01 结账确认 | PAYER 模式时显示"扫付款人会员码"（可选） |
| 后台 | M-06 规则配置中心 | 新增"会员产品"（列表、编辑、权益版本表单与历史）和"储值与会员规则"两个分页 |
| 后台 | M-07 用户与会员（新） | 输入用户编号查询：基本信息、会员卡（停用 / 恢复）、余额与流水（调整）、学生资格、欠款 |

## 7. 测试策略

- **引擎**：`benefit_amount` 表驱动（FREE / DISCOUNT / NONE、多段、封顶后、含 / 不含加班、舍入）。
- **服务**：S5b-AC-01~15；付清重放的幂等（会员卡、充值）；产品停售；自定义金额校验；停用 / 恢复。
- **并发**：S5b-AC-12 两个连接同时储值支付。
- **API**：路由权限表更新；幂等重放。
- **前端单元**：权益摘要文案（`benefitText`）。
- **冒烟**：顾客 C-12 充值 → 模拟支付 → 余额；店员结账 → 顾客 C-07 储值支付 → 玩家关闭。

## 8. 风险与备选

- **付清时同步调用 MBR**：付清发生在支付回调事务里，MBR 出错会让回调失败、支付平台重试——这是期望行为（不能收了钱不开通）。MBR 的这几个调用只做本地写入，不调外部服务。
- **每日次数的并发**：次数在付清时才记，两张同时打开的报价可能都用了同一次。为避免复杂的预占，接受这一点（记入 open-questions），后台可从核销记录看到。
- **配置存 plt**：MBR 与 TXN 读写自己 key 的配置版本，通过 `plt.service.config`，不碰对方的 key。
