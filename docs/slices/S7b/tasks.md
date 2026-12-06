# S7b 拼团 — 任务（tasks）

> 更新：2026-12-06 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 迁移、模型、设置字段；通知端口与模拟实现 —— 完成标准：迁移可升降 · 关联 RSV-05/09
- [x] T02 发起 / 加入 / 退出 / 取消 / 大厅 / 详情；截止任务；成团与取消提醒 —— 完成标准：S7b-AC-01~06、08 通过 · 关联 RSV-05~07/09
- [x] T03 SES 到店关联泛化（party_id）；arrivals 含拼团 —— 完成标准：S7b-AC-07 通过；`make api`
- [x] T04 小程序 C-10 拼团、拼团详情与分享、S-02、S-10 拼团分页 —— 完成标准：lint、构建通过，手工走通 · 关联 RSV-07/08
- [x] T05 后台设置字段；冒烟；文档（erd、events、modules、state-machines、open-questions、SPEC）；推送 —— 完成标准：CI 全绿

## 计划外改动

- `/rsv/arrivals` 的返回值从预约列表改为 `{reservations, parties}`（S-02 同时列出拼团）；SES 注册口的 `check` / `mark` 增加 `kind` 参数（RESERVATION / PARTY）。
- 成团后一直没到店的拼团原规格没有终态，会一直占发起人的条数：增加 `rsv.party.sweep` 在结束时间过后转 COMPLETED（`PARTY_ENDED`，未到店），记入 open-questions 40。
- 新增错误码 `RSV_PARTY_TOO_LATE`（开始时间早于"现在 + 截止提前量"）、`RSV_PARTY_ORGANIZER`（发起人退出）、`RSV_PARTY_NOT_MEMBER`、`RSV_PARTY_NOT_FOUND`。
- 小程序新增分享适配 `share.link`（H5 复制链接，小程序提示右上角转发）和拼团详情页 `customer/PartyDetail`（IA 未编号，C-10 子页）。
- 后端新增配置 `NOTIFY_PROVIDER`（默认 mock）。
