# 埋点规范

> 状态：**已冻结 v1**（议程 D7，2026-12-05） · 更新：2026-12-05 · 关联：DAT-02、DAT-04 · SPEC §9
> 业务事实以后端的领域事件为准（[events.md](../architecture/events.md)）。埋点只记录**前端行为**（看了什么、点了什么、在哪一步离开），不能用埋点去统计营收、人次等业务指标。

## 1. 采集方式

- 前端通过统一的埋点适配层上报，页面代码不直接调用任何第三方 SDK。
- 批量上报到后端接口，写入 `dat.analytics_event`；网络失败时本地缓存，稍后重发。
- MVP 不接入第三方统计平台；以后要接入时，只替换适配层。

## 2. 事件字段

| 字段 | 说明 |
|---|---|
| `event_name` | 见 §3 |
| `occurred_at` | 客户端时间；服务端另记接收时间 |
| `user_id` | 已登录时填写；未登录时为空 |
| `client_id` | 设备上随机生成的标识，不是设备号 |
| `app` | miniapp-customer / miniapp-staff / admin-web |
| `page_id` | 页面编号，如 C-05（见 [information-architecture.md](../ui/information-architecture.md)） |
| `entry` | 进入方式：qr / nfc / share / tab / notification / direct |
| `props` | 少量与事件相关的业务 ID（table_id、title_id 等） |
| `app_version` | 前端版本 |

**禁止**写入：昵称、手机号、头像、支付信息、自由文本输入的内容。

## 3. 事件清单

| 事件 | 触发 |
|---|---|
| `page_view` | 进入页面 |
| `scan_open` | 通过扫码或碰 NFC 打开页面（props：tag 类型、目标页） |
| `join_confirm_click` | 点击"确认入桌" |
| `checkout_click` / `checkout_cancel_click` | 点击结账 / 取消结账 |
| `pay_method_select` | 选择支付方式 |
| `coupon_select` | 手动更换优惠券 |
| `game_search` | 桌游库搜索（只记筛选条件和结果数，不记搜索的原文） |
| `game_detail_view` | 进入桌游详情（props：title_id、来源） |
| `wishlist_toggle` | 加入或取消想玩 |
| `placement_start` | 点击登记在桌（props：扫码还是列表选择） |
| `service_call_click` | 呼叫服务（props：类型） |
| `reservation_start` / `party_join_click` | 开始创建预约 / 点击加入拼团 |
| `membership_view` / `topup_view` | 查看会员产品 / 充值页 |
| `report_share` | 生成个人报告分享图 |
| `staff_action` | 店员端主要按钮（props：动作名、page_id）；用于统计操作步数 |

新增事件时先改本表，并升级 DAT-04 指标字典中受影响的定义。

## 4. 关键漏斗

| 漏斗 | 步骤 |
|---|---|
| 入桌 | `scan_open`（桌位）→ `page_view` C-05 → `join_confirm_click` → 后端 `SEAT_CLAIMED` |
| 结账 | `checkout_click` → `pay_method_select` → 后端 `ORDER_PAID` |
| 登记在桌 | `placement_start` → 后端 `GAME_PLACED`（同时比较扫码和列表选择的占比，用于 ADR 0006 的复审） |
| 预约 / 拼团 | `reservation_start` → 后端 `RESERVATION_CREATED`；`party_join_click` → 后端 `PARTY_JOINED` |

前端事件和后端事件通过 `user_id` 和时间窗口关联，不要求一一对应。

## 5. 保留

原始埋点保留 13 个月（可配置），之后只保留按营业日汇总的结果。
