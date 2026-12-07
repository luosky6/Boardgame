# S14g 小程序宽屏适配与店员端封面 — 方案（plan）

> 更新：2026-12-07 · 规格：[spec.md](spec.md)

1. **字号与模式**：`apps/miniapp/src/index.html` 不再用 Taro 默认的放大脚本，改为自己的脚本：读本机记住的模式（auto / phone / wide），算出是否宽屏，在 `<html>` 上加 `layout-wide` 或 `layout-phone`（屏宽大于手机窗口时再加 `layout-framed`），设根字号（手机 = 40 × 窗口宽 / 750，限 20~23px；宽屏固定 22px），并设 `--app-w`、`--app-x`（内容列宽和左边距）。窗口变化时重算。脚本挂 `window.__bgLayout`，供适配层读写。
2. **样式**：`app.scss` 新增 S14g 段：`.page` 限宽居中；固定元素（底部栏、浮条、浮动按钮、弹层、标签栏）用 `--app-x` 收进内容列；宽屏下标签栏改左侧竖栏（`.page:has(.tab-bar)` 让出左边），网格类多列。
3. **适配层**：`adapters/platform` 增加 `layoutMode`（get / set / 演示按钮挂载），只在 H5 生效；`app.ts` 在模拟模式下挂演示按钮。
4. **封面**：后端 `CopyOut.title_cover_url`，`make api`；`components/Cover`；S-05、S-06 使用。
5. **验证**：后端测试；浏览器在 1280×800、375×812 逐页核对主要页面；冒烟加一步切换布局。
