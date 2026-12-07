# S14d 店员端页面定稿落地 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 纯函数（`services/staffMap.ts`）

- `staffMapLayout(elements, floor, tables, opts)`：取当前楼层元素，裁剪外接范围，算每个元素的像素框；桌子按最小尺寸放大并保持中心；返回桌框、设施框、画布宽高、没上图的桌。
- `boardStats(board)`：在店人数、空桌数 / 总数。
- `tableTone(table)`：空闲 / 使用中 / 预定 / 超员或结账中 / 停用。
- 测试：`test/staff-map.test.mjs`。

## 2. 组件与页面

- `components/BoardTable`：一张桌卡（平面图和列表共用），保留 `id="tb-<桌>"`、`.board-table`、`.seat`、"+1"、"空闲"等冒烟依赖。
- `staff/S01Tables`：头部、统计、视图切换（`s01.view`）、楼层切换（`s01.floor`）、平面图画布、未上图列表、浮条、桌位卡（复用 `components/Sheet`）。
- `staff/S09More`：宫格。
- `app.scss`：Taro `Button` 统一样式（H5 `taro-button-core`、小程序 `button`）。

## 3. 冒烟

- 桌位会话流程点有人的桌后先点"详情"再进 S-03；其他选择器不变。
