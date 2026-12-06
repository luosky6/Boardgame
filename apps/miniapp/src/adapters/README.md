# 适配层（硬性规则 6）

小程序里所有平台能力（`wx.*`、`Taro.*` 的平台接口）只能在本目录调用。页面和业务代码只导入 `@/adapters`。
ESLint 会拦截本目录以外的平台调用（见 `.eslintrc.js`）。

| 目录     | 能力                                                                      | mock 行为                                | weapp 实现                       |
| -------- | ------------------------------------------------------------------------- | ---------------------------------------- | -------------------------------- |
| auth     | 登录，换取一次性 code                                                     | 选择演示用户，返回 `mock:<用户>`         | `wx.login`（S2）                 |
| pay      | 拉起支付                                                                  | 弹窗选择成功 / 失败                      | `wx.requestPayment`（S5）        |
| scan     | 扫码、NFC                                                                 | 从演示码值中选择；`simulateNfc` 模拟碰卡 | `wx.scanCode`、NFC（S3）         |
| notify   | 订阅消息授权                                                              | 直接返回已授权，打印日志                 | `wx.requestSubscribeMessage`     |
| track    | 埋点                                                                      | 输出到控制台                             | 批量上报后端（S9）               |
| platform | 页面跳转、本地存储、提示、HTTP 请求、分享（S7b）、实时信号与提示音（S8a） | Taro 跨端接口；实时信号 H5 读 SSE        | 实时信号改为轮询、提示音改为振动 |

每个能力目录：`index.ts` 定义接口，`mock.ts` 是模拟实现，`weapp.ts` 是正式实现（没实现前抛出"未实现"）。
用环境变量 `TARO_APP_ADAPTER`（`mock` | `weapp`）选择实现，见 `adapters/index.ts`。
