# 设计规范

> 状态：**已冻结 v2**（v1 议程 D6，2026-12-05；v2 视觉定稿 S14a，2026-12-07） · 更新：2026-12-07 · 关联：M3 · SPEC §4
> v2 起视觉定为"方向 B"（靛蓝主色、浅灰底、白卡片、细边框），定稿画布见 S14a spec。本文件约定的是"怎么做才能换得动"，以及与业务相关的展示规则。

## 1. 主题变量（必须遵守）

- 所有颜色、圆角、字号、间距、阴影都**只能使用主题变量**，页面和组件里禁止写死具体数值。
- 三端共用同一份设计令牌（design tokens），放在 `packages/` 下，由它生成：小程序端的 NutUI 主题变量、后台的 TDesign 主题变量。
- 当前主题（v2）：主色 `#3F51D8`；具体取值只写在 `packages/design-tokens/tokens.json`，这里不重复。
- 换肤只改令牌文件，不改页面。

| 令牌类别 | 示例名称 |
|---|---|
| 颜色 | `color-brand(-dark/-light)`、`color-success/warning/danger(-light)`、`color-neutral-light`、`color-text-primary/secondary/placeholder`、`color-bg-page/card`、`color-border`、`color-sidebar`（后台侧栏） |
| 桌位状态色 | `color-table-available`、`color-table-occupied`、`color-table-reserved`、`color-table-maintenance`、`color-table-alert` |
| 字号 | `font-size-xs` ~ `font-size-xl`、`font-size-amount`（金额） |
| 间距 / 圆角 | `space-1` ~ `space-6`、`radius-sm/md/lg/xl` |
| 阴影 | `shadow-card`（卡片）、`shadow-float`（弹层）、`shadow-brand`（主色凸起按钮） |

**小程序通用件（S14a）**：样式类 `.card`、`.tag--brand/success/warning/danger`、`.seg`（分段切换）、`.sec`（分区标题）、`.note`（说明条）；图标用 `components/Icon`（SVG 遮罩 + `currentColor`，跟随文字颜色）；行内样式的尺寸用 `layout.px()` 换算。

## 2. 三端的风格差异

| 端 | 风格 |
|---|---|
| 顾客端 | 卡片式、留白多、重要操作用大按钮；底部导航五格，中间凸起"会员码"按钮 |
| 店员端 | 信息密度高、列表为主；常用操作一步可达；兼顾手机竖屏和平板横屏 |
| 后台 | TDesign，表格和表单为主；深色侧边栏 |

## 3. 业务展示规则

| 项 | 规则 |
|---|---|
| 金额 | 后端返回整数分，前端只负责格式化为"¥12.50"，**不做任何计算**；优惠显示为负数行 |
| 时间 | 后端返回 UTC，前端按 `Asia/Shanghai` 显示；时长显示为"2 小时 15 分" |
| 实时时长 | 游玩中心的计时由前端按服务端给的开始时间本地走秒；**预估费用定期向服务端请求**，不在前端计算 |
| 状态 | 状态名称和颜色一律以术语表和状态机为准，前端不自己发明状态 |
| 术语 | 界面文字使用术语表中的叫法（入桌登记、玩家、访客、绑定、结账、在桌、归位…） |
| 隐私 | 公开页面（桌位页、首页地图）不显示任何人的信息；顾客在小程序里只看自己的计时；账单只对付款的用户、玩家本人和有权限的员工显示 |

## 4. 通用页面状态

每个页面都要处理：加载中、空状态、出错（可重试）、无权限、离线。写操作要防止重复提交，并携带幂等键。

## 5. 确认与危险操作

- 绑定、支付必须用户主动点击确认；碰 NFC 或扫码只打开页面（R7）。
- 移除玩家、解除绑定、修正开始时间、代结账转欠款、打折、免单、退款：弹出二次确认，并且必须填写原因。
- 没有权限的操作，按钮直接不显示，而不是点了之后报错。
