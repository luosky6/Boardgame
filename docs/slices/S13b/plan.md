# S13b 会员分群与自动化运营 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 后端

- SES：`service/stats.py` 新增 `visit_summary(session, window_start) -> dict[user_id, VisitSummary]`（首次、最近到店营业日，区间内到店天数）。
- TXN：`service/stats.py`（或 finance）新增 `spend_by_user(session, t0) -> dict[user_id, int]`；`promotions.issue_system(session, template_id, user_id, reason)` 以系统身份发 1 张券（复用发券审计和 `COUPON_ISSUED` 事件），返回券 ID。
- IAM：`stats.active_user_ids(session)`、`stats.user_briefs(session, ids)`。
- MBR：models 四张表；`service/segments.py`（设置、计算、刷新、汇总、名单）；`service/automation.py`（规则增改、执行、记录）；定时任务 `mbr.segments`（每小时，当天没刷新过才刷新）；hooks 订阅 `USER_DELETED`；api；权限点 `mbr.segment.manage`。
- 通知模板 `MBR_AUTOMATION`（模拟实现只记日志）。
- 测试：`tests/mbr/test_segments.py`（AC-01、02、06）、`tests/mbr/test_automation.py`（AC-03~05）。

## 2. 后台

- M-07 用户与会员改成分页：查找（原页面）、分群（汇总卡片、R×F 分布、名单筛选、手动刷新、设置）、自动化（规则表、新建 / 编辑对话框、执行记录）。

## 3. 文档

- membership-rules 新增"生命周期与分群""自动化运营"两节；metrics 新增分群口径；erd、events（USER_DELETED 订阅者）、permissions、IA（M-07）、open-questions；SPEC 路线表与变更记录；CHANGELOG；CLAUDE.md；handover 运维（定时任务）。
