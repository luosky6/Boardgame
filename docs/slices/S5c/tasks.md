# S5c 点单、团购券与退款 — 任务（tasks）

> 更新：2026-12-06 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 迁移与模型：商品分类、商品、待结账点单、团购券类型与核销、退款；订单 refunded_fen 与新枚举 —— 完成标准：迁移可升降 · 关联 TXN-04、TXN-06、TXN-08
- [x] T02 商品目录与点单：目录管理、SES 点单入口、点单取消、报价带点单与会员商品折扣、作废回 PENDING、储值范围 —— 完成标准：S5c-AC-01~07 通过 · 关联 TXN-04
- [x] T03 团购券：类型管理、核销 —— 完成标准：S5c-AC-08、09 通过 · 关联 TXN-06
- [x] T04 退款：各渠道、会员卡与充值退款、参考金额、并发 —— 完成标准：S5c-AC-10~15 通过；`make api` · 关联 TXN-08、MBR-03、MBR-05
- [x] T05 小程序：C-09、C-06 我的点单、店员代点与取消、OrderPanel 核销券与退款 —— 完成标准：lint、构建、单元测试通过
- [x] T06 后台：M-06 商品、团购券；M-08 退款 —— 完成标准：lint、构建通过，手工走通
- [x] T07 种子、冒烟、文档（erd、events、modules、state-machines、SPEC 路线、open-questions）；推送 —— 完成标准：CI 全绿

## 计划外改动

- 微信退款失败时整笔回滚（不留 FAILED 记录），提示重试：退款里的储值处理先于外部调用，回滚才能保证账一致。`refund.status` 的 FAILED 留给正式实现的异步通知。
- 顾客点单时自己的玩家正在结账：返回 `TXN_NEED_SEAT`（店员代点仍是 `SES_SEAT_NOT_ACTIVE`）。
- `OrderOut` / `PayOrderOut` 加 `wallet_cap_fen`，前端据此提示"部分商品不能用储值"。
