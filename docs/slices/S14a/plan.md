# S14a 视觉定稿落地：设计令牌、通用样式与底部导航 — 方案（plan）

> 状态：自审通过，待用户复核 · 更新：2026-12-07 · 规格：[spec.md](spec.md)

## 1. 设计令牌

- `packages/design-tokens/tokens.json` 换成方向 B 的值，新增 §4 的令牌和 `shadow` 组；`build.mjs` 映射补上 NutUI、TDesign 对应变量（主色深浅、圆角）；重新生成 `dist/`；测试补新令牌。

## 2. 小程序

- `app.scss`：卡片（16 圆角、细边框）、标签 `.tag--*`、分段 `.seg`、小节标题 `.sec`、说明条 `.note` 等通用类，全部用变量。
- `components/Icon`：内置线性图标（与定稿同一套路径），SVG 数据 URI 作 `mask-image`、`background-color: currentColor`，颜色跟随文字颜色和令牌变量，不在 URI 里写死颜色。尺寸是设计稿单位，行内样式经 `layout.px()`（`Taro.pxTransform`）换算。
- `components/TabBar`：图标 + 文字；顾客端中间格是会员码按钮，点击打开 `IdentityCodeSheet`；未登录走登录页。
- `components/IdentityCodeSheet`：把 C-11 的动态码逻辑抽出来（50 秒刷新、关闭停止），C-11 改用它。
- C-01、C-11 去掉 `HealthBadge`。
- 测试：IdentityCodeSheet 的刷新与停止（vitest，假定时器）。

## 3. 后台

- `Layout.tsx`：TDesign `Menu theme='dark'`，背景用 `--color-sidebar`。

## 4. 文档

- design-system.md 升到 v2（§1 令牌表、§2 风格）；IA 的 C-11 会员码入口、全局导航；SPEC 路线表加 S14a~S14e、§14 变更记录；CHANGELOG。
