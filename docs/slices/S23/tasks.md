# S23 前端写死的规则数字改为可配置 — 任务（tasks）

> 状态：已完成 · 更新：2026-12-17 · 需求 ID：PLT-06、PLT-05 · 规格：[spec.md](spec.md)

- [x] 后端：8 项规则加进各模块配置键（新建 `iam.settings`、`txn.settings`），按配置校验，种子写默认值
- [x] 后端：`/iam/password-policy`、`/dat/public-settings` 免登录接口；预约设置 `wish_max`、登记行 `delete_minutes`、点单目录 `qty_max`、积分汇总 `expiring_soon` / `expiring_days`；dat / txn 设置接口带范围上限
- [x] 后端：新错误码 `RSV_WISH_TOO_MANY`、`TXN_QTY_LIMIT` 及三语译文；pytest 覆盖 S23-AC-01~09（`tests/plt/test_s23_settings.py`）
- [x] 前端：两端读接口值，文案数字改为翻译参数；`translateError` 支持 `details` 代入 `{{limit}}`
- [x] 前端：后台设置页加输入项；日期选择器按上限收回
- [x] 前端：上海时区偏移合并到 `packages/i18n`（`SHANGHAI_OFFSET_MS`、`toShanghai`、`shanghaiYmd`）
- [x] S23-AC-10：`apps/miniapp/test/s23-no-hardcode.test.mjs` 源码扫描
- [x] 追加（用户 2026-12-17 决定「截断并返回标记」）：`ProductOrderOut.truncated`（商品、请求数、实际数）；小程序点单后提示三语文案；pytest S23-AC-11、`cart.test.mjs`；`make api`
- [x] 浏览器：后台「密码与点单上限」页保存密码长度 10 后接口返回 10，已改回 8

## 计划外改动

- 小程序 `staff/S14Work`、`customer/C11Me`、`services/managerRule.ts` 也有写死的时区偏移，一并改为引用共享定义。
- 后台用户积分 `UserPointsOut` 补 `expiring_days`，文字显示"N 天内过期"。
- 报表范围上限由 dat 调用 txn 公开 service `report_max_days()` 取值（原 `txn.REPORT_MAX_DAYS` 常量删除），渠道报表同样受它约束。

## 已知限制 / 按默认实现

- 登记可删除时间为 0 时，接口直接返回不可删除。
- 点单时同一商品分多次加入、合并后超过上限：仍截断到上限下单，但响应返回 `truncated`，小程序提示顾客（S23-AC-11）；只有单条数量超限才报 `TXN_QTY_LIMIT`。
- 店员登记页"N 分钟内可删除"的提示从当天登记行读取，当天没有登记时不显示。
- 渠道保留天数在小程序启动时异步读取，读到之前按默认 7 天。
- 外部因素报表 366 天、工作记录 31 天的范围上限不在本切片，仍为后端常量。
- 日期选择器超出上限是选完后收回并提示，不是选择过程中置灰。
