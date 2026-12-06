# S10a 自动优惠与优惠券 — 方案（plan）

> 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 后端（全部在 TXN 模块）

- `txn/promotions.py`（纯函数，无数据库）：`PromotionConfig` 各种类的 pydantic 模型、`applies(promo, seat)` 条件判断、`raw_discount(promo, seat)` 单项金额、`choose(seat, candidates)` 互斥 / 叠加方案；`coupon_discount(coupon, seats)` 券金额与分摊。复用 `pricing.SeatFee`。
- 模型：`Promotion`、`CouponTemplate`、`Coupon`、`FirstTimeOrder`；行种类 `PROMOTION`、`COUPON`；迁移 0025。`coupon` 部分索引 (user_id, status)；`coupon.order_id` 索引。
- `service/promotions.py`：自动优惠和券模板的增改查（审计）；发券、作废、列表；`me_coupons`；`active_promotions(session)`。
- `service/coupons.py`：`lock_best(order, payer)`、`apply_coupon(order, coupon_id|None, user)`（换券、重算合计）、`release(order_id)`、`use(order_id)`、`coupon_options(order, user)`。
- `orders._seat_lines`：会员权益之后调用 `promotions.choose`；会员权益只有被选中时才输出 REDEMPTION 行；SEAT_TIME 快照加 `user_id`。
- `orders.quote`：`_time_order` 之后若有付款人 → `coupons.lock_best`；`void_order` → `coupons.release`。
- `benefits.on_paid`（时长费订单）：`coupons.use`、写 `first_time_order`。
- `orders.discountable_fen`、`vouchers._hours_cover`：统一的"玩家优惠汇总"函数 `seat_discounts(lines)`。
- `reports`：`promotion_discount_fen`。
- `pay.pay_view` 加券信息；`api.py` 加接口；`schemas.py` 加入参出参。

## 前端

- 后台 `pages/rules/Promotions.tsx`、`pages/rules/Coupons.tsx`，在 `rules/index.tsx` 注册分页；财务日报加一列。
- 小程序 `services/txn.ts` 加券接口；C-07 加券选择；新页 `customer/C16Coupons`；C-11 入口；`app.config` 注册。

## 测试

- `tests/txn/test_promotions.py`：AC-01~04、06（纯函数 + 结账端到端）。
- `tests/txn/test_coupons.py`：AC-05、07。
- 冒烟：后台 M-06 优惠分页、C-16 页面可打开。

## 风险

- 叠加方案"按比例作用在前一步结果上"与真实收银的直觉可能不同：写清楚并记 open-questions。
- 会员权益在 S5b 是先选卡后计次数：玩家最终没用卡时，同一订单里其他玩家的次数判断会偏保守（只影响同一订单里同一张卡的多个玩家）。
