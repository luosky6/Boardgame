# S14b 门店地图 v2 — 任务（tasks）

> 更新：2026-12-07 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 模型、迁移 0042 —— 完成标准：S14b-AC-01 · 关联 STR-05
- [x] T02 接口与校验、在店状态带楼层 —— 完成标准：S14b-AC-02~04 有测试并通过
- [x] T03 生成 API 类型、种子两层 —— 完成标准：`make api` 无差异、`make seed` 可重复执行
- [x] T04 后台编辑器与 M-01 平面图 —— 完成标准：S14b-AC-05 冒烟通过
- [x] T05 小程序平面图楼层切换 —— 完成标准：lint、浏览器看过
- [x] T06 文档、推送 —— 完成标准：CI 全绿

## 计划外改动

- 地图颜色（后台 `components/FloorMap.tsx`、小程序 `FloorMap/index.scss`）顺手改成令牌变量，去掉写死的颜色（design-system §1）。
- 小程序新增纯函数 `services/floorMap.ts`（楼层筛选、绘制顺序）及测试，后台按同样顺序画。
