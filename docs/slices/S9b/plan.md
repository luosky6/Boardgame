# S9b 个人数据与报告 — 方案（plan）

> 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 后端

- DAT：`models.PersonalReport`、迁移 0023；`service/personal.py`（纯计算 + 取数，按任意 [first, last] 营业日区间生成统计，`None` 表示全部）；`jobs.py` 加 `dat.reports.generate`；`hooks.py` 订阅 `USER_DELETED`；`api.py` 加 `/dat/me/*`。
- SES / GAM / IAM 在各自 `service/stats.py` 加只读接口，只查自己的表。
- 计算放纯函数（时段归类、区间重叠、排序），单测覆盖。

## 前端

- 小程序：`customer/C14Data`（统计 + 报告列表）、`customer/C14Report`（报告页 + 分享卡片）；`services/dat.ts`；C-11 加入口；路由、app.config 注册；`usePageView`。
- 柱图用简单的 View 条形（小程序不引图表库）。

## 风险

- 历史数据多时实时统计变慢：只查本人玩家及其会话，量很小。
- 报告任务需要遍历上月有记录的用户：SES 提供 `users_with_seats(first, last)`，一次查询。
