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
- [x] T10 收尾：store-map 图例、英文单复数、后端文字按码 / 模板翻译（订单行 `desc_code`、`tt()`）、S-08 通知列表
- [x] T11 逐页审核两端英 / 日（[后台](audit-admin.md)、[小程序](audit-miniapp.md)），问题当场修复

## 计划外改动

- 小程序 Taro 构建要把 `packages/i18n` 加进 `config/index.ts` 的 `SHARED` 编译列表（和 store-map、labels 一样直接引用源码）。
- 页面里手拼的日期统一改用共享包的 `fmt*`：中文显示略有变化（如拼团日期条 `12-15` → `12月15日`、租借时间 `12/15 14:30` → `12月15日 14:30`、后台时间列统一 `2026-12-15 14:30`）。
- 后台地图编辑器新增元素的默认文字（门、文字、包厢、楼梯、前台）按当时语言写入数据；业务数据不翻译，之后可自行改名。
- 后台对账 CSV 导入的"类型"列除中文外也接受 payment / refund、支払い / 返金；导入模板的表头、天气导入的表头和天气词仍是中文（后端按中文解析，说明文字里已写明）。
- 小程序标签栏、导航栏标题在 `usePageView` 里按语言改写；页面标题表 `src/i18n/pageTitles.ts` 与各页 `index.config.ts` 的一致性有测试（`test/page-titles.test.mjs`）。
- `package.json` 的根 `lint` 也跑 `check-i18n.mjs`，CI 的前端任务因此会检查。
- 收尾（用户 2026-12-15 要求）：
  - 订单行加 `desc_code` / `desc_params`（迁移 0050，只加可空列，不影响订单行的禁止修改触发器；金额参数是整数分）；gam 通过 txn 公开 service 的 `items` 第三项传说明码，模块边界不变。
  - 追加（后端原因 / 提示按码，用户 2026-12-15 要求）：`Reason`（`str` 子类，带 `code` + `params`，`backend/app/core/reasons.py`）；券来源 `coupon.source_code` / `source_params`（迁移 0051，`AdminCouponOut` 返回）；注销阻碍原因 `details.reason_items`（与 `reasons` 按下标对应，码 `IAM_STAFF_ACTIVE`、`SES_PLAYING`）；在桌登记提示 `PlaceOut.warning_items`（`EXPANSION_NO_BASE`、`EXPANSION_NO_PARTNER`）；预约预留确认的 `details.at`；停用桌位 / 欠款拦绑定本来就是错误码，补 `STR_TABLE_IN_USE`、`SES_BIND_BLOCKED` 译文。前端纯函数 `miniapp/services/reasons.ts`、`admin-web/src/reasons.ts`，词条 `reason-codes.ts`；库存状态不能登记在桌由 `errorText` 按 `details.status` 拼。
  - 共享包新增 `tt()`（后端中文句的整句 / 模板句翻译）和英文复数的 `by` 参数；`store-map` 包依赖 `@boardgame/i18n`。
  - S-08 工单页签顶部新增店员通知列表（先取列表再标记已读、铃铛红点清零、点通知跳转），此前通知只有未读数、不显示文字。
  - 后端 bug：配件检查没填备注时，原因文字曾写出字面量 `None`，已修。
  - `confirm()` 弹窗在 H5 下的按钮改按语言传词条（日文用短写「取消 / OK」，Taro H5 限 4 字）；模拟支付弹窗按钮改短词条。
  - 审核发现并修复：日文下若干按钮 / 列宽 / 金额换行，英文里露出的全角标点，楼层名重复（1F 1F），`tt()` 过宽模板把任意句拆开，拼团卡片日文残留中文等；明细见两份审核表。
- 用户决定后追加（2026-12-15）：
  - 桌游批量导入同时接受中文 / 英文 / 日文表头（逐列别名、可混用，`gam/service/import_columns.py`）；`ImportIssue` 加 `code` + `params`（列名取用户上传的原表头），前端按码拼三语报错；导入模板接口 `?lang=zh|en|ja`，导入页新增英 / 日表头模板下载。唯一的中文显示变化：「人数下限不能大于上限」改显示用户自己的表头。
  - 券来源文字（迁移 0051，`txn.coupon.source_code` / `source_params`）、注销阻碍原因（`details.reason_items`）、扩展登记提示（`PlaceOut.warning_items`）、预约预留确认（`details.at`）做成三语：后端 `core/reasons.py` 的 `Reason`（`str` 子类，值仍是中文原文并带 code / params），前端按码拼文字，旧数据回退 `tt()`；`STR_TABLE_IN_USE`、`SES_BIND_BLOCKED` 补了错误码译文。
- 已知限制（需要时单独跟进）：
  - 导出 CSV 的表头保持中文（用户决定，不改）；日文「教学」「规则讲解」保持「インスト」「ルール解説」（用户决定，不改）。
  - 小程序审核未覆盖：会员优惠行与取消券行（仅单测）、C06 本桌有桌游、拼团主办方视角、C08 处理中 / 失败状态；这几处已读源码确认文案走 `t()`。
- 原有已知限制：`@boardgame/store-map` 的图例文字、地图里区域 / 元件名是门店数据；`badge-art` 的徽章名在页面渲染处翻译；店长录入的规则文字按原文显示。

## 追加：租借与自动化残留（2026-12-17，PLT-09）

- [x] T12 规格 / 方案补充（见 [spec](spec.md) §8、[plan](plan.md) §5）
- [x] T13 租借「这盒{状态}，不能租出」：沿用 `details.status`，小程序 `detailedErrorText` 加 `GAM_COPY_NOT_RENTABLE`，词条 + 测试
- [x] T14 自动化跳过原因：迁移 0052 加 `automation_run.reason_code`，`AutomationRunOut.reason_code`，后台 `runSkipReason` 按码翻译，后端 / 前端测试
- [x] T15 `make api`、erd、CHANGELOG、交接卡

计划外 / 说明：旧执行记录没有码，原文不在词条里，英 / 日文下仍显示中文原文（历史数据，不回填）。
