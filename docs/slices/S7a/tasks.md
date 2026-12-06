# S7a 预约 — 任务（tasks）

> 更新：2026-12-06 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 RSV 模块骨架、迁移、设置；TXN 押金来源与 `forfeited_at` —— 完成标准：迁移可升降 · 关联 RSV-01/04
- [x] T02 创建 / 修改 / 取消 / 列表；押金订单、付清确认、退还与没收；爽约与过期任务 —— 完成标准：S7a-AC-01、02、06~10 通过 · 关联 RSV-01/03/04
- [x] T03 SES 预留与到店关联；桌况 `held`；日报押金没收 —— 完成标准：S7a-AC-03~05、11 通过；`make api` · 关联 RSV-02/04
- [x] T04 小程序 C-10 预约、S-10 预约管理、S-01 已预定、S-02 关联与二次确认 —— 完成标准：lint、构建通过，手工走通
- [x] T05 后台 M-06 预约设置、日报押金没收列 —— 完成标准：lint、构建通过，手工走通
- [x] T06 冒烟、文档（erd、events、modules、state-machines、permissions、open-questions、SPEC 路线）；推送 —— 完成标准：CI 全绿

## 计划外改动

- 依赖方向：原计划 SES → RSV，但 RSV → GAM → SES 会成环；改为 SES 提供注册口 `register_reservation_links`，RSV 在 `hooks.py` 注册（modules.md 已更新）。
- 押金订单来源名用 `RSV_DEPOSIT`（`source_type` 列 16 字符）；押金订单不能用储值付（没收计入收入时不混入赠送金额）。
- 预约设置的修改权限用现有的 `plt.config.manage`，不新增权限点。
- GAM 新增公开方法 `title_names(ids)`（RSV 显示想玩的作品名）。
- S-10 支持 `?day=YYYY-MM-DD` 直接打开某个营业日（冒烟测试用，与时段无关）。
- 小程序纯函数 `services/reserveTime.ts` 及单测 `test/reserve-time.test.mjs`。
