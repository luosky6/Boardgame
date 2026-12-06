# S13b 会员分群与自动化运营 — 任务（tasks）

> 更新：2026-12-07 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 SES / TXN / IAM 只读统计与系统发券；MBR 画像、阶段、RFM、刷新 —— 完成标准：S13b-AC-01、02、06 通过；迁移可升降 · 关联 MBR-10
- [x] T02 自动化规则与执行记录 —— 完成标准：S13b-AC-03~05 通过；`make api` · 关联 MBR-09
- [x] T03 后台 M-07 分群、自动化分页 —— 完成标准：lint、构建通过，浏览器走通
- [x] T04 文档、冒烟、推送 —— 完成标准：CI 全绿

## 计划外改动

- 查看权限没有沿用 `iam.user.view`（店员默认有），新增 `mbr.segment.view`（店长才有），因为名单含消费金额；spec §5 已同步。
- M-07 原页面改为「查找」分页；`docs/handover/operations.md` 定时任务表顺带补上 S12b 的 `gam.rental.sweep`。
