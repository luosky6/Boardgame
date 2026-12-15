# S22 前端多语言 — 任务（tasks）

> 更新：2026-12-15 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 规格、方案、ADR 0012，SPEC 登记 PLT-09 与 S22
- [x] T02 共享包 `packages/i18n`：运行时、格式化、共用词条、错误码译文、测试
- [x] T03 后台绑定：LangProvider、TDesign locale、顶栏与登录页切换、`errorText` / `yuan` 接入
- [x] T04 小程序绑定：适配层存储、`useT`、页面标题改写、三种模式与登录页的语言入口、`errorText` / `yuan` 接入
- [x] T05 检查脚本 `scripts/check-i18n.mjs` 接入 `make lint`
- [x] T06 后台全部页面与组件抽取文案、英日翻译
- [x] T07 小程序全部页面与组件抽取文案、英日翻译
- [x] T08 `make lint`、`make test`、`make weapp`；浏览器抽查两端主要页面英文、日文截图
- [x] T09 文档：tasks 勾选、SPEC 路线表、CHANGELOG

## 计划外改动

- 小程序 Taro 构建要把 `packages/i18n` 加进 `config/index.ts` 的 `SHARED` 编译列表（和 store-map、labels 一样直接引用源码）。
- 页面里手拼的日期统一改用共享包的 `fmt*`：中文显示略有变化（如拼团日期条 `12-15` → `12月15日`、租借时间 `12/15 14:30` → `12月15日 14:30`、后台时间列统一 `2026-12-15 14:30`）。
- 后台地图编辑器新增元素的默认文字（门、文字、包厢、楼梯、前台）按当时语言写入数据；业务数据不翻译，之后可自行改名。
- 后台对账 CSV 导入的"类型"列除中文外也接受 payment / refund、支払い / 返金；导入模板的表头、天气导入的表头和天气词仍是中文（后端按中文解析，说明文字里已写明）。
- 小程序标签栏、导航栏标题在 `usePageView` 里按语言改写；页面标题表 `src/i18n/pageTitles.ts` 与各页 `index.config.ts` 的一致性有测试（`test/page-titles.test.mjs`）。
- `package.json` 的根 `lint` 也跑 `check-i18n.mjs`，CI 的前端任务因此会检查。
- 已知限制：`@boardgame/store-map` 的图例文字、地图里区域 / 元件名是门店数据；`badge-art` 的徽章名在页面渲染处翻译；"N days" 英文单数（1 days）未单独处理；后端返回的通知正文、规则文字按原文显示。
