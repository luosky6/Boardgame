# S22 前端多语言 — 方案（plan）

> 更新：2026-12-15 · 规格：[spec.md](spec.md) · 选型：[ADR 0012](../../architecture/adr/0012-frontend-i18n.md)

## 1. 结构

```
packages/i18n/                 共享运行时（零依赖、不碰平台接口）
  src/index.ts                 Lang、语言状态（get/set/subscribe）、t()、N_()、插值与英文复数、词典合并
  src/format.ts                金额（分 → ¥ / CN¥）、日期时间（Asia/Shanghai，按语言）
  src/errors.ts                后端错误码 → [英, 日]；translateError(code, 原文)
  src/terms.ts                 共用词条：术语表叫法、通用按钮、packages/labels 的状态名
  test/*.test.mjs              node:test
apps/admin-web/src/i18n/
  index.tsx                    LangProvider（TDesign ConfigProvider、按语言重建路由树）、useT、LangSwitch
  locales/<区域>.ts            后台词典，每条 '中文': ['英', '日']
apps/miniapp/src/i18n/
  index.ts                     初始化（经 adapters.storage 读写 app.lang）、useT、页面标题改写
  pageTitles.ts                路由 → 标题（与 *.config.ts 一致，测试校验）
  locales/<区域>.ts            小程序词典
apps/miniapp/src/components/LangSwitch   三种模式共用的"语言"行与选择弹层
scripts/check-i18n.mjs         lint-i18n（spec §5）
```

## 2. 关键做法

- `t(key, params?)`：查当前语言词典；中文或查不到时返回键本身（再做插值）。`params.count` 存在且译文是 `{one, other}` 时按 `Intl.PluralRules` 选。键带语境写 `'开台|按钮'`，调用 `t('开台', { ctx: '按钮' })`，中文显示 `|` 之前的部分。
- `useT()`：`useSyncExternalStore(subscribe, getLang)`，返回绑定当前语言的 `t` 和 `lang`；组件里一律用它，事件处理和服务层可直接用全局 `t()`（调用时取当前语言）。
- 错误：两端 `errorText(e)` 改为 `translateError(e.code, e.message)`；前端自己产生的错误文案也走 `t()`。
- 金额：两端 `money.ts` 的 `yuan()` 改为调用 `formatFen()`（读当前语言）；输入换算不变。
- 页面标题：小程序 `usePageView` 已在每个页面调用，在其中按当前路由改写导航栏标题（`nav.setTitle`），语言变化时也改写。
- 后台 CSV 导出表头按当前语言。

## 3. 实现分工

1. 主 agent：共享包、两端绑定、切换入口、检查脚本、共用词条与错误码译文。
2. 页面抽取与翻译按目录分批并行（frontend-dev），每批只改自己的文件、只写自己的词典文件；共用词条由主 agent 维护，批次里不重复定义（检查脚本报冲突）。
3. 主 agent 合并、解决冲突、跑 `make lint`、`make test`、浏览器抽查。

## 4. 风险

- 文案长度：英文、日文比中文长，窄按钮和标签栏可能换行 → 抽查截图，必要时缩短译文（不改布局令牌）。
- 小程序主包体积：词典进主包；H5 无影响，`make weapp` 检查构建能过，正式上线前按 ADR 0012 复审。

## 5. 追加：租借与自动化残留（2026-12-17）

- 租借：错误本来就带 `details.status`，不改后端，前端 `detailedErrorText` 增加一支，词条放小程序 `reason-codes.ts`。
- 自动化：`automation_run` 加可空列 `reason_code`（迁移 0052，无回填），写入跳过时存 `AppError.code`；接口 `AutomationRunOut.reason_code`；后台 `runSkipReason` 有码用 `translateError`，无码原样。
- 迁移只加可空列，不影响历史；`make api` 重新生成客户端。
