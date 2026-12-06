# S7b 拼团 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 1. 后端

- RSV：models 加 `Party`、`PartyMember`；`service/parties.py`（发起、加入、退出、取消、大厅、详情、我的、按日、截止任务）；hooks 订阅 `PARTY_CONFIRMED`、`PARTY_CANCELLED` 发通知；`sweep` 增加截止检查；`RsvSettings` 加三个拼团字段。
- PLT：`service/notify.py` 通知端口 + `adapters` 模拟实现（记录到内存列表供测试，日志只记模板和人数）。
- SES：注册口从"预约"泛化为"到店关联"：`RegisterIn.party_id`；`check` / `mark` 带类型（RESERVATION / PARTY），一次只能关联一个。
- 迁移 0018 `rsv_party`。测试 `tests/rsv/test_parties.py` 覆盖 S7b-AC-01~08。

## 2. 小程序

- C-10 拼团分页：大厅（筛选）、发起表单、我的拼团；新页 `customer/PartyDetail`（详情、加入 / 退出 / 取消、分享）。
- 适配层：`notify.requestSubscribe`（已有）在发起、加入前调用；新增 `share` 平台能力（小程序转发 / H5 复制链接）。
- S-02：待关联列表加拼团；S-10：拼团分页。

## 3. 后台

- M-06 预约设置加三个拼团字段。
