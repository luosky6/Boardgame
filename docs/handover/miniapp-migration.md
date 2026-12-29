# 小程序迁移手册

> 状态：生效 · 更新：2026-12-07 · 关联需求：M2、M3、M6 · SPEC：§2.2 · 决策：[ADR 0004](../architecture/adr/0004-mvp-dev-and-migration.md) · 切片：[S11](../slices/S11/spec.md)

MVP 以 H5 运行，所有平台能力都走**适配层**，并有模拟实现（mock）。迁移成正式微信小程序，主要工作是：配置项目、实现各个正式适配器、调整链接与通知、真机测试。业务页面和后端业务逻辑不需要改。

## 1. 准备

- 企业主体的小程序 AppID、微信支付商户号（[deployment.md](deployment.md) §7.1）。
- 已部署好正式域名的后端（HTTPS、ICP 备案）。
- 微信开发者工具。

## 2. 项目配置与构建

| 项 | 位置 | 改成 |
|---|---|---|
| AppID | `apps/miniapp/project.config.json` 的 `appid` | 正式 AppID（现在是 `touristappid`） |
| 适配器 | 构建时环境变量 `TARO_APP_ADAPTER` | `weapp` |
| 后端地址 | 构建时环境变量 `TARO_APP_API_ORIGIN` | `https://<正式域名>`（H5 同域所以留空；小程序必须写全） |
| 后端适配器 | 服务器 `.env` | `WECHAT_APP_ID`、`WECHAT_AUTH_ADAPTER=weapp`、`PAY_PROVIDER=wechat`、`NOTIFY_PROVIDER=weapp`、`GROUP_BOT_PROVIDER=wecom` |

构建：

```bash
TARO_APP_ADAPTER=weapp TARO_APP_API_ORIGIN=https://<正式域名> pnpm --filter miniapp build:weapp
```

用微信开发者工具打开 `apps/miniapp`（`miniprogramRoot` 指向 `dist/weapp`）。CI 每次都编译一次微信小程序产物（`make weapp`），保证代码能编译。

分包：主包只有首页、登录等公共页面，顾客页面在 `customer` 分包，店员页面在 `staff` 分包（`apps/miniapp/src/app.config.ts`）。提审前在开发者工具"代码依赖分析"里确认主包不超过 2 MB。

## 3. 正式适配器

每个能力的接口定义在 `index.ts`，模拟实现在 `mock.ts` 或 `Mock*` 类，正式实现的位置已经留好，目前抛出"未实现"。**只改适配器，不改调用方。** 微信登录和支付完成真机登录、回调、退款和对账验收后，再把 `weapp`、`wechat` 加进 `backend/app/core/config.py` 的 `READY_WECHAT_AUTH_ADAPTERS`、`READY_PAY_PROVIDERS`；不加，正式环境不能启动；验收时在 `APP_ENV=dev` 的环境填 `weapp`、`wechat` 即可，不用先改名单（[S46](../slices/S46/spec.md)）。

### 3.1 后端

| 能力 | 文件 | 接口 | 正式实现要点 |
|---|---|---|---|
| 微信登录 | `backend/app/iam/adapters/wechat.py` `WeappWechatAuth` | `exchange_code(code)` → openid（和 unionid）；`exchange_phone_code(code)` → 手机号 | 调 `code2Session`、`getPhoneNumber`；AppSecret 只放环境变量（需在 `core/config.py` 增加配置项） |
| 微信支付 | `backend/app/txn/adapters/pay.py` `WechatPayProvider` | `create`（下单，返回小程序调起支付的参数）、`verify`（回调验签解析）、`query`（主动查单；没付返回 `None`，结果不明必须抛异常）、`close`（关单；平台说已支付返回 `False`，结果不明抛异常）、`refund`（退款）、`query_refund`（查退款结果；平台没有这笔返回 `None`，结果不明必须抛异常） | APIv3；回调地址 `https://<域名>/api/v1/txn/callbacks/wechat`；金额一律整数分；`refund` 多为异步，返回 `PENDING`，`txn.refund.sweep` 每分钟用 `query_refund` 查到最后结果；`FAILED` 只用于平台明确拒绝；退款编号 `refund_id` 直接用作 `out_refund_no`，平台没收到时会用同一编号重新提交；`txn.payment.sweep` 每分钟对超时支付查单、关单；顾客重新发起支付时，过期的旧支付先查单、关单再开新单（S32）；`create` 会收到付款人的 `payer_openid`，为空时要拒绝，openid 不得写进日志；`create`、`refund` 都在线程里调用，要自己设超时，总时长明显小于 2 分钟（超过后定时任务会接手同一笔退款）；商户私钥、APIv3 密钥只放环境变量或挂载文件 |
| 订阅消息 | `backend/app/plt/service/notify.py` `WeappNotifier` | `send(user_ids, template, data)` | 把内部模板编码映射到微信模板 ID 和字段；按用户查 openid（IAM 公开 service）；用户没授权或额度用完时静默失败（发送失败不影响业务） |
| 店员群机器人 | `backend/app/plt/adapters/group_bot.py` `WecomGroupBot` | `send(msg)` | POST 到 `GROUP_BOT_WEBHOOK`；消息只含桌号、类型、链接，不含个人资料（[ADR 0008](../architecture/adr/0008-staff-notification-group-bot.md)） |

内部模板编码（`grep -rn "notify.send" backend/app` 可查全）：`PARTY_CONFIRMED`、`PARTY_CANCELLED`（拼团成团、取消）、`WISHLIST_AVAILABLE`（想玩的桌游有货）。

实现后：

- 后端测试里模拟实现的用例保持不变；正式实现另写测试（用录制的请求、响应，不调用真实接口）。
- 支付回调必须在**公网 HTTPS** 可达；回调幂等已由服务层保证（AC-07），适配器只负责验签和解析。

### 3.2 小程序

文件都在 `apps/miniapp/src/adapters/`（说明见该目录的 `README.md`）。

| 能力 | 文件 | 正式实现要点 |
|---|---|---|
| 登录 | `auth/weapp.ts` | `login()` 调 `wx.login` 返回 code；`getPhoneCode()` 需要配合 `<Button openType="getPhoneNumber">`，页面 C-15 要改成按钮回调取 code |
| 支付 | `pay/weapp.ts` | `pay(params)` 用后端返回的参数调 `wx.requestPayment`；返回 `submitted` 后页面以后端确认为准（C-08 "处理中"），**不能**按客户端结果显示支付成功 |
| 扫码 / NFC | `scan/weapp.ts` | `scan()` 调 `wx.scanCode`；`onNfc()` 用 `wx.getNFCAdapter`，**只有安卓支持**，iOS 用扫码代替；读到的码只用来打开页面（硬性规则 7） |
| 订阅消息 | `notify/weapp.ts` | `requestSubscribe(templateIds)` 把内部编码映射成微信模板 ID 后调 `wx.requestSubscribeMessage`；必须在用户点击的回调里调用 |
| 埋点 | `track/weapp.ts` | 已实现（上报后端），确认网络失败时存本地重发 |
| 平台 | `platform/index.ts` | 实时信号：H5 用 SSE，小程序改为轮询（已按 `TARO_ENV` 分支，确认间隔）；提示音改为振动；分享走 `onShareAppMessage` |

还需要接入订阅授权的地方：C-03"加入想玩"时请求 `WISHLIST_AVAILABLE`（现在只有拼团页请求了拼团两个模板）。

## 4. 链接与二维码

桌位、桌游盒、订单码现在是网址：`{PUBLIC_BASE_URL}/t/<令牌>`、`/g/<令牌>`、`/p/<令牌>`，H5 由 Nginx 跳到对应页面。小程序里：

1. 小程序后台 → 开发管理 → 开发设置 → **扫普通链接二维码打开小程序**，按 `https://<域名>/t/`、`/g/`、`/p/` 三个前缀配置，分别打开 C-05 桌位页、C-03 桌游详情、C-07 订单支付，并按要求把校验文件放到域名根目录（可以加一个 Nginx `location`）。
2. 页面从 `q` 参数（编码后的原链接）里解析令牌；H5 里令牌在路由参数，两边都要支持。
3. `PUBLIC_BASE_URL` 必须是正式域名；**换域名后要在 M-04 重新发放全部桌位标签**、重新打印。
4. NFC 标签写入同样的网址（NDEF URI），安卓碰卡后同样打开对应页面。
5. **获客渠道**（S13a）：H5 渠道链接 `{PUBLIC_BASE_URL}/c/<渠道编号>` 跳到启动页 `pages/index/index?ch=<编号>`。小程序里二选一：把 `/c/` 也配成扫普通链接二维码的前缀，启动页从 `q` 里解析编号；或者用 `wxacode.getUnlimited` 生成小程序码，`page` 为启动页、`scene` 为 `ch=<编号>`，启动页用 `decodeURIComponent(options.scene)` 取出。拿到编号后照常调用 `services/channel.ts` 的 `rememberChannel`，其余（本地保存 7 天、登录时提交）不用改。

## 5. 域名与后台配置

小程序后台 → 开发管理 → 服务器域名：

- request 合法域名：`https://<正式域名>`
- 业务域名（如有 web-view）：同上

后台扫码登录（IAM-06）：后台网页显示二维码，店员用小程序"店员模式 → 更多 → 扫一扫"扫码确认。小程序里扫码走 `scan` 适配器，码值是 `bg:` 开头的内部码，不需要额外配置。后台网页构建时可设 `VITE_MOCK_LOGIN=false` 隐藏"模拟扫码"（正式环境后端本来就拒绝）。

## 6. 平台差异检查表

- [ ] 页面栈：小程序最多 10 层，跳转多的流程（结账 → 支付 → 结果）用 `redirectTo`。
- [ ] 没有 DOM：页面不使用 `window`、`document`（ESLint 已拦截适配层之外的平台调用）。
- [ ] 样式：rpx 与 px、字体、安全区；在 iPhone 和安卓真机各看一遍三端主要页面。
- [ ] 下载文件：后台的 CSV 导出只在网页后台，小程序不提供。
- [ ] 后台运行：小程序在后台时收不到实时信号，店员靠常驻平板和群机器人（ADR 0008）。
- [ ] 手机号、头像、昵称：按微信最新规范（头像昵称填写能力）。

## 7. 提审前

- [ ] 真机走一遍 [manual-tests.md](manual-tests.md) 中与小程序相关的条目，用真实支付（小额）验证支付、退款、对账。
- [ ] 隐私保护指引里列出：手机号（可选）、昵称头像、位置（不使用）、订阅消息。
- [ ] 正式环境后端启动检查通过（[deployment.md](deployment.md) §7.4）。
- [ ] 体验版给店长和店员试用至少一个营业日。
