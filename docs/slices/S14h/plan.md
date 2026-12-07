# S14h 小程序尺寸修正、桌况平面图与店员端扫码 / 消息入口 — 方案（plan）

> 更新：2026-12-07 · 规格：[spec.md](spec.md)

1. `packages/design-tokens/src/build.mjs` 增加 `miniapp.css`（px 数值 × 2），package exports 加一项；测试覆盖；`app.ts` 改引入。
2. `index.html` 宽屏根字号与内容列、竖栏按屏宽比例。
3. `services/staffMap.ts` 按轴缩放（设计单位），S-01、BoardTable 用 `layout.px` 渲染；BoardTable 平面图模式固定高度；单元测试。
4. TabBar 店员端中间扫码按钮；`components/MessageBell`；店员页面挂铃铛，去掉旧图标与"更多"气泡。
5. `services/storeScene.ts`：按定稿把地图元素换成面片（墙分边、桌游墙格子、椅子、光圈、桌签）、横店竖转、按真实变换算缩放；`components/StoreMap3D` 只渲染面片，每层一个独立 3D 场景（跨层排序会出错），平面视图共用；C-01 用新图例；单元测试。
6. `nav.web`（适配层）、`services/mode` 的 `isManager` / `openAdmin`、`TARO_APP_ADMIN_URL`；C-01、C-11、S-09 加入口。
7. 共享包 `packages/store-map`（场景、整图摆放 `layoutMap`、样式、图例），小程序和后台各写一个薄渲染组件；Taro 编译包含该包；地图高度撑满剩余屏幕、叠放层距平分。
8. 种子：认出 S10b 原样的单层演示地图并升级成两层；测试。
9. 浏览器在 375、768、1280、1920 宽核对；冒烟；文档；推送。
