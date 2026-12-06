# S9a 店铺状况、指标字典与埋点 — 方案（plan）

> 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 后端

- 新模块 `app/dat/`：`models.py`（schema `dat`）、`metrics.py`（字典常量）、`schemas.py`、`service/`（`definitions.py`、`overview.py`、`tracking.py`）、`api.py`、`jobs.py`；登记到 `registry.py`、`main.py`；迁移 0022。
- 统计全部在 DAT 里用纯函数计算（区间交集、中位数、15 分钟曲线），输入是各模块只读接口返回的轻量 dataclass；纯函数单独单测。
- 各模块新增只读接口放在各自 `service/stats.py`（SES、GAM、OPS）或已有文件（MBR `memberships.py`），只查自己的表；TXN `reports.daily` 从 `service/__init__` 导出。
- 埋点校验在 pydantic 模型外再做一层逐条校验（单条违规不让整批 422）：请求体先按宽松结构解析，再逐条用严格模型验证。`INSERT ... ON CONFLICT (id) DO NOTHING` 去重。
- `dat.settings` 用 `config.ensure_default`；种子 `seed_dat` 调 `ensure_definitions`。

## 前端

- 小程序：`adapters/track/batcher.ts`（共用的批量上报器，依赖 platform 的 `request`、`storage`）；`hooks/usePageView.ts`；各页面接入；`services/dat.ts` 不需要（上报走适配层）。
- 后台：`src/track.ts`（批量上报，`Layout` 里按路由发 page_view）；`pages/overview/`（M-01）；`pages/ops/Registrations.tsx` 所在的 M-02 改为页签容器：登记、埋点、指标字典。
- 曲线和柱图用手写 SVG（不引图表库），颜色用 design-tokens。

## 风险

- 实时计算在区间较长时变慢：62 天上限 + 查询只取必要列；以后加 `daily_metric`。
- 埋点接口不登录也能调用：限制每批 50 条、字段长度，丢弃违规条目；以后需要时在网关加限流。
