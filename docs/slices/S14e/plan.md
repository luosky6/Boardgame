# S14e 后台页面定稿落地 — 方案（plan）

> 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 改动位置

| 位置 | 改动 |
|---|---|
| `apps/admin-web/src/components/StoreMap3D.tsx` + `store-map-3d.css` | 后台版立体图（从小程序 `StoreMap3D` 移植，类名一致，尺寸换成真实像素） |
| `pages/overview/index.tsx` + `overview.css` | 地图卡加"立体 / 平面"和层级切换；新增 `PendingCard`；两栏网格 |
| `pages/store/LayoutEditor.tsx` + `layout-editor.css` | 工具条、三栏（元件库 / 画布 / 属性）、缩放 |
| `pages/rules/index.tsx` + `rules.css` | Tabs 改左侧竖排、加说明 |
| `src/layout.css` | 侧栏 sticky |

不改后端、不改接口、不改冒烟用到的文字（"门店地图 · 空桌"、"保存地图"、"加一层"、"删除本层"、各规则分类名）。

## 风险

- 小程序和后台各有一份立体图实现：两边样式独立维护（后台不依赖 Taro）；只共用类名和画法。
