# S12a 等位 — 方案（plan）

> **已撤销（2026-12-07）**：实现并上线后用户决定不需要等位（"用不上这个功能"）。代码、页面、设置已全部删除，迁移 0030 删除等位号表；本文件只作记录。

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 后端（RSV）

- models 加 `WaitlistTicket`；迁移 0029。
- `service/waitlist.py`：取号（顾客 / 代取）、我的号（含前面组数）、摘要、今天的队列、叫号、入座、过号、取消、`sweep`、注销取消、`waiting_count`。号码分配用 `pg_advisory_xact_lock(store + 营业日)`；状态变更先锁行（FOR UPDATE）。
- `RsvSettings` 加 `waitlist_enabled`、`waitlist_call_minutes`。
- hooks：`WAITLIST_CALLED` / `WAITLIST_EXPIRED` / `WAITLIST_CANCELLED` → `notify.send`；`TABLE_RELEASED` → 有人等就 `notify.notify_staff`；`USER_DELETED` → 取消当前号。
- jobs：`rsv.waitlist.sweep` 每分钟。
- PLT `on_signal`：`WAITLIST_*` → 实时信号 `waitlist`。
- api 路由（§5）；`make api`。测试 `tests/rsv/test_waitlist.py` 覆盖 S12a-AC-01~10。

## 2. 小程序

- `services/rsv.ts` 加等位接口与状态文字。
- C-01 首页加等位卡片（摘要、取号、我的号、取消，15 秒刷新）。
- S-10 加"等位"分页（队列、代客取号、叫号 / 入座 / 过号 / 取消），订阅实时信号 `waitlist`。

## 3. 后台

- M-06 预约设置加两个等位字段。

## 4. 文档

- state-machines §11 → 新的等位小节；events、erd、modules、IA、open-questions、acceptance 与 testing 追溯表、manual-tests、SPEC 路线（S12 拆 S12a / S12b）与变更记录、CHANGELOG、handover README。
