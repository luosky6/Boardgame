# S5d 对账与收入 — 技术方案（plan）

> 状态：**已审核 v1（自审通过，待用户复核）** · 更新：2026-12-06
> 对应规格：[spec.md](spec.md)（已冻结 v1）

## 1. 涉及模块

| 模块 | 改动 | 对外新增 |
|---|---|---|
| TXN | 对账批次与比对、收入日报、支付 / 退款列表、顾客账单 | 事件 `RECONCILIATION_COMPLETED`、`RECONCILIATION_ITEM_RESOLVED` |
| MBR | 给日报提供储值流水汇总、会员卡有效期 | `ledger_entries(start, end)` → `[LedgerEntry(type, bucket, amount_fen, ref_type, ref_id, created_at)]`；`wallet_totals()` → 全店本金 / 赠送余额；`memberships_by_orders(order_ids)` → `{order_id: (valid_from_day, valid_to_day)}` |
| STR | 营业日边界 | `day_bounds(day)` → (开始, 结束) UTC；`day_resolver()` → 把时刻换成营业日的函数（一次读门店配置） |
| IAM | 权限目录加 `txn.reconcile`（默认只有店长） | — |

依赖方向不变：TXN → MBR、STR。TXN 不读 MBR 的表，只用上面的 service 返回的数据。

## 2. 数据库

迁移 0014 `20261206_txn_recon.py`（txn）：

| 表 | 要点 |
|---|---|
| `reconciliation_batch` | store_id、channel(WECHAT/VOUCHER/CASH/OTHER_OFFLINE)、platform（VOUCHER 必填，其余空；CHECK）、business_day、source(IMPORT/COUNT)、status(BALANCED/HAS_DIFF/RESOLVED)、internal_fen、external_fen、matched_count、diff_count、created_at、created_by；索引 (store_id, business_day) |
| `reconciliation_item` | batch_id(FK)、seq、kind(PAY/REFUND/VOUCHER/TOTAL)、result(MATCHED/AMOUNT_MISMATCH/ONLY_EXTERNAL/ONLY_INTERNAL)、ref_id（支付 / 退款 / 核销 ID，可空）、order_id（可空）、external_ref、internal_fen、external_fen、resolved_at、resolved_by、resolution_note；索引 (batch_id, seq) |

## 3. API

| 方法 | 路径 | 权限 | 幂等 | 说明 |
|---|---|---|---|---|
| GET | `/api/v1/txn/payments` | `txn.finance.view` | — | `business_day`、`channel`、`limit` → 已确认支付列表 |
| GET | `/api/v1/txn/refunds` | `txn.finance.view` | — | `business_day`、`channel` → 退款列表 |
| GET | `/api/v1/txn/reconciliations` | `txn.finance.view` | — | `business_day?`、`channel?` → 批次列表 |
| GET | `/api/v1/txn/reconciliations/{id}` | `txn.finance.view` | — | 批次 + 全部比对结果 |
| POST | `/api/v1/txn/reconciliations` | `txn.reconcile` | 是 | `{channel, platform?, business_day, rows?: [{kind, ref, amount_fen}], counted_fen?}` → 批次（201） |
| POST | `/api/v1/txn/reconciliation-items/{id}/resolve` | `txn.reconcile` | 是 | `{note}` → 批次 |
| GET | `/api/v1/txn/reports/daily` | `txn.finance.view` | — | `from`、`to` → `{days: [DailyReport], total: DailyReport}` |
| GET | `/api/v1/txn/me/orders` | 登录 | — | `before?`、`limit` → 我的账单 |
| GET | `/api/v1/txn/me/orders/{id}` | 登录 | — | 我的账单详情（OrderOut） |

## 4. 关键实现

- **`txn/service/recon.py`**：`create(channel, platform, day, rows | counted, actor)`：
  1. 校验（未来日、重复单号）；按 `str.day_bounds` 取时间窗。
  2. 取系统侧：WECHAT → CONFIRMED 支付（confirmed_at 在窗内）+ SUCCEEDED 退款（completed_at 在窗内）；VOUCHER → REDEEMED 核销（created_at 在窗内、platform 相同）；CASH / OTHER_OFFLINE → 支付合计 − 退款合计。
  3. 比对：WECHAT 用 `(kind, ref)`，ref 同时接受我方 ID 与平台号（建两个索引字典）；VOUCHER 用规范化券码；按"系统侧顺序 + 只在对方"写 item。
  4. 写批次、item、审计、事件。
- **`txn/service/reports.py`**：`daily(from, to)`：
  1. 时间窗 = [from 的开始, to 的结束)；`day_of = str.day_resolver()`。
  2. 一次查出：窗内付清的结账 / 商品订单 + 窗内营业日生成的欠款订单（含行）；窗内确认的支付（连订单 source_type）；窗内完成的退款（连订单 source_type、核销结算价）；有效期与窗口相交的会员卡订单（MBR 给有效期，TXN 用自己的订单金额和退款）；MBR 流水（窗内）。
  3. 纯函数 `amortize(paid, days, refunds)` 单独单测。
  4. 储值赠送抵扣：流水 SPEND/BONUS，`ref_type=PAYMENT` 且该支付属于经营订单；储值退款的本金：流水 REFUND/PRINCIPAL 同理。
- **`txn/service/bills.py`**：`my_orders`、`my_order`：`bill_to_user_id = me OR EXISTS(payment.payer_user_id = me)`，排除无支付的 VOIDED。
- 支付适配层加 `download_bill(day) -> list[BillRow]`（模拟返回空），后台不使用，留给接手方。

## 5. 前端

| 终端 | 页面 | 说明 |
|---|---|---|
| 后台 | M-08 改为分页：订单（原有）、支付、退款、对账、收入日报 | 对账：新建弹窗（渠道 / 平台 / 营业日；CSV 文件或清点金额；模板下载）、批次详情抽屉（差异处理）；CSV 解析是纯函数，放 `src/csv.ts` |
| 小程序 | C-11 加"我的账单 ›"；新页 C-13 `customer/C13Bills`（列表；`?id=` 为详情，复用 OrderPanel 只读模式或一个轻量视图） | 未付清的显示"去支付" |

## 6. 适配层

支付适配层新增 `download_bill`（模拟实现返回空列表）。没有其他平台能力。

## 7. 测试策略

- 服务测试：S5d-AC-01~13 各一条；`amortize` 单元测试（余数分配、退款在有效期前 / 中 / 后）。
- 路由：权限表（finance.view 与 reconcile）、幂等重放。
- 后台：CSV 解析单元测试（表头、金额、重复）。
- 冒烟：后台登录后打开 M-08 的收入日报和对账分页；API 新建现金对账得到结果。

## 8. 风险

- 日报实时计算的性能：MVP 单店数据量小（每天数百单），62 天上限；之后由 DAT 日结快照替代。
- 营业日按时刻换算依赖门店切日时刻；切日时刻修改后历史报表口径会变——记入 open-questions，S9 日结快照时固定。
