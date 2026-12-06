# S8b 清单、交接班与登记 — 方案（plan）

> 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 后端（OPS 模块内）

- `ops/models.py` 加六张表与工单两列；迁移 0021（升级、降级都验证）。
- `ops/service/checklists.py`：模板 CRUD（key 保持）、今天视图、勾选（`begin_nested` + 唯一约束防并发重复建执行）。营业日用 STR `business_day`。
- `ops/service/handovers.py`：预览汇总（复用 tickets / exceptions / checklists 的查询）、提交（部分唯一索引）、接班（转工单，复用 tickets 的发布函数）、撤回；事件 `HANDOVER_*`。
- `ops/service/registrations.py`：店员登记、删除窗口、顾客想玩（GAM `title_names(listed_only)` + `available_counts`）、区间汇总。
- `ops/service/work.py`：工作记录聚合（SQL group by），作品名用 GAM `title_names`，员工名用 IAM `staff_names`。
- `tickets.complete` 加教学参数。
- PLT 订阅 `HANDOVER_CREATED` / `HANDOVER_ACKNOWLEDGED` → 站内通知；`plt.signal` 映射为 `handover` 信号。
- 种子加三张模板。

## 前端

- 小程序：`services/ops.ts` 扩展；新页 S11Checklist、S12Handover、S13Register、S14Work（app.config、routes）；S-09 入口；S-08 教学完成弹窗；C-03 想玩按钮。
- 后台：`pages/Templates.tsx`（M-10）、`Staff.tsx` 加工作量分页、`pages/analytics`（M-02 登记分页）、M-06 运营分页加流失原因。

## 风险

- 交接转工单要和工单的乐观锁 / 行锁一致：接班时按负责人锁定处理中的工单再改。
- 想玩接口不要求在桌，要防刷：同人同作品同营业日唯一。
