# S5d 对账与收入 — 任务（tasks）

> 更新：2026-12-06 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：进行中
- 阻塞：无

## 任务清单

- [x] T01 迁移与模型：对账批次、比对结果；权限点 `txn.reconcile`；STR `day_bounds` / `day_resolver`；MBR 流水与会员卡有效期查询 —— 完成标准：迁移可升降 · 关联 TXN-09
- [x] T02 对账：新建（导入 / 清点）、比对、处理差异、列表；支付 / 退款列表 —— 完成标准：S5d-AC-01~04、13 通过 · 关联 TXN-09
- [x] T03 收入日报与顾客账单 —— 完成标准：S5d-AC-05~12 通过；`make api` · 关联 TXN-10、C-13
- [ ] T04 后台 M-08：支付、退款、对账、收入日报分页 —— 完成标准：lint、构建、CSV 单元测试通过，手工走通
- [ ] T05 小程序 C-13 我的账单 —— 完成标准：lint、构建通过，手工走通
- [ ] T06 冒烟、文档（erd、events、modules、state-machines、permissions、open-questions、SPEC 路线）；推送 —— 完成标准：CI 全绿

## 计划外改动
