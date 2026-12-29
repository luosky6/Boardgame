# 前端写法约定

> 状态：生效 · 更新：2026-12-24 · 关联：M3 · SPEC §4
> 主题变量、三端风格、金额和时间的显示、页面状态、危险操作见 [design-system.md](design-system.md)；多语言见 [i18n.md](../architecture/i18n.md)。本文只写怎么按定稿做、用什么现成的件。

## 1. 按 UI 定稿做（用户硬性要求）

**定稿是用户逐页确认过的最终视觉。** 实现以定稿为准，而不是以你的审美、组件库默认样式或"常见做法"为准。

定稿画布有：
- `FinalCustomer`（顾客端 C-xx）
- `FinalStaff`（店员端 S-xx）
- `FinalAdmin`、`AdminShowcase`（后台 M-xx）
- 若干单页补充稿，如 `AllGames`、`C02Arrivals`、`RatePrompt`

画布由主 Agent 拉取到 `.ui-final/`（不提交到仓库），预览地址是 http://localhost:8766/。**如果你看不到定稿，就向用户或主 Agent 要对应页面的截图，不要凭印象做。**

改任何页面之前，按顺序完成：

1. **找到定稿里对应的页面**，照着它的结构、区块顺序、文案、数值样式和交互做。
2. **查 [final-gaps.md](final-gaps.md)**。用户后来另做决定、因而不按定稿做的地方都记在那里，以那里的记录为准。
3. **定稿里没有的页面或元素**：在定稿和现有代码里找同类页面，复用它的骨架。
   - 设置页照着同类设置页写；
   - 列表页照着同类列表页写；
   - 二级页照着同类二级页写。
4. **只用令牌和现成的组件**，不新增视觉样式（见 §2）。
5. **自检**：把页面和定稿、同类页面放在一起看（见 §5）。如果有差异，要么改到一致，要么登记进 final-gaps 并说明原因。

**协调的判断标准**：用户看到这个页面时，应该认不出哪部分是后来加的。

## 2. 视觉上不要做的事

- **不要引入**：
  - 渐变、插画、表情符号图标、新字体、新的阴影层级；
  - 第二种主色，或者用状态色做装饰；
  - 动画效果（组件库自带的除外）。
- 令牌名只增不删，新增令牌要先问用户。
- 文字用自然、完整的常见说法，不压缩成别扭的短语：写"拍照识别"，不写"拍照填数"；写"保存到我的对局"，不写"存对局"。

三端的典型写法（风格见设计规范 §2）：

| 端 | 典型写法 |
|---|---|
| 顾客端 | `.card` 分块；`.sec` 作分区标题；数字突出、说明文字弱化 |
| 店员端 | 二级页用"返回箭头 + 标题"的页头，没有底栏；列表行带右侧操作 |
| 后台 | 规则配置是"左侧分区 + 右侧卡片表单"；列表是"筛选 + 表格 + 弹窗编辑" |

## 3. 两个前端工程

**微信小程序**（`apps/miniapp`，Taro + React + TS，MVP 以 H5 运行）：
- 顾客页面在 `src/customer/`，店员页面在 `src/staff/`。
- 平台能力**只在** `src/adapters/`，有 mock 和 weapp 两套实现。**页面里禁止直接调用 `wx.*`**，ESLint 会检查。
- **碰 NFC 或扫码只用来打开页面**，不能直接触发入桌、付费或结账。
- 组件库用 NutUI React Taro，套用 TDesign 主题变量。新增的非标签页要在 `index.config.ts` 里设置 `navigationStyle: 'default'`。
- 内联 `style` 不经过 px 换算，所以字号和间距写在 scss 里；行内的尺寸用 `layout.px()` 换算。
- 通用样式类：`.card`、`.tag--brand/success/warning/danger`、`.seg`、`.sec`、`.note`。图标用 `components/Icon`，颜色跟随文字。
- 先复用 `src/components/` 里的现成件，例如 `Sheet`、`Cover`、`RateStars`、`QrCode`、`PlaceholderPage`、`BadgeMedal`。
- 徽章图形只从徽章素材库 `@boardgame/badge-art` 取（奖章用 `medalUri`，小程序用 `components/BadgeMedal`），不在页面里另画、不另写铜银金颜色；新增素材和奖章规则见[设计规范](design-system.md) §1。奖章的光泽版只用于大图，这是唯一允许渐变的地方。
- 改动必须能编译成微信小程序产物（`make weapp`）。

**店长后台**（`apps/admin-web`，React + Vite + TS + TDesign React）：
- 数据请求用 TanStack Query；写操作用 `pages/common.ts` 的 `useWrite`，它统一处理成功和失败的提示，并刷新缓存。
- 外框：
  - 左侧是 216 宽的深色侧栏，顶部是 60 高的白色顶栏；
  - 面包屑格式为"首页 / 当前页"；
  - 菜单由 `menu.ts` 按权限点过滤。
- **二级和三级界面统一用 `components/Detail.tsx`**：
  - 组件有 `Detail`、`DetailHead`、`Section`、`InfoGrid`、`Pill`、`Empty`。`Pill` 的色调有 green、blue、orange、red、gray、violet。
  - 抽屉加 `className='detail-drawer'`；弹窗统一用全局的 `dialog.css`。
- 照着现成页面写：
  - 详情抽屉：`pages/games/Titles.tsx`、`pages/finance/OrderDrawer.tsx`；
  - 规则设置：`pages/rules/Rentals.tsx`，并在 `pages/rules/index.tsx` 的 `SECTIONS` 中注册；
  - 列表加弹窗：`pages/rules/Vouchers.tsx`。
- 覆盖 TDesign 样式时，`className` 加在组件的根元素上，用复合选择器（`.x.t-table`），不用后代选择器。

## 4. 代码风格

- **不要对整个文件运行 prettier 或其他格式化工具。** 项目风格是：
  - 不加分号；
  - 单引号，JSX 属性也用单引号；
  - 不加尾逗号；
  - 行宽约 120~180。

  修改时照着所在文件的现有风格写。

## 5. 交付前的自检清单

- [ ] 已找到对应的定稿页或同类页面，区块顺序和文案一致；
- [ ] 没有写死的颜色、字号、间距、圆角、阴影（可以 grep 一下 `#` 和 `px`）；
- [ ] 金额、数量、日期的格式与同类页面一致（如 `¥12.50`、`2 小时 15 分`、`12-08 18:30`）；
- [ ] 状态标签的颜色和文字取自状态机和术语表；
- [ ] 加载、空、出错、无权限的状态都已处理，而且样式与同类页面一致；
- [ ] 没有权限时按钮隐藏；危险操作有二次确认并要求填写原因；
- [ ] 顾客端在 390 宽的屏幕上看过，店员端在手机和平板上都看过，后台在 1440 宽的屏幕上看过；
- [ ] 隐私：
  - 公开页面不显示任何人的信息；
  - 顾客看不到同桌其他人的计时和账单；
  - 邀请码、会员码只在本人页面显示。
