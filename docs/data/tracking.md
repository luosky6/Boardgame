# 埋点规范

> 状态：**已冻结 v1**（议程 D7，2026-12-05；2026-12-06 按 core-flow v2 修订绑定与订单支付埋点；S9a 实现采集、汇总与清理） · 更新：2026-12-06 · 关联：DAT-02、DAT-04 · SPEC §9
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
| `entry` | 进入方式：qr / nfc / share / tab / notification / direct（标签链接带 `via=nfc` 时为 nfc，见文末细则） |
| `props` | 少量与事件相关的业务 ID（table_id、title_id 等） |
| `app_version` | 前端版本 |

**禁止**写入：昵称、手机号、头像、支付信息、自由文本输入的内容。

## 3. 事件清单

| 事件 | 触发 |
|---|---|
| `page_view` | 进入页面 |
| `scan_open` | 通过扫码或碰 NFC 打开页面（props：tag 类型、目标页） |
| `bind_confirm_click` | 在 C-05 点击"就是我"确认绑定 |
| `order_pay_click` | 在 C-07 订单支付页点击微信支付（结账由店员发起，小程序没有结账按钮） |
| `coupon_select` | 手动更换优惠券 |
| `game_search` | 桌游库搜索（只记筛选条件和结果数，不记搜索的原文） |
| `game_detail_view` | 进入桌游详情（props：title_id、来源） |
| `wishlist_toggle` | 加入或取消想玩（C-03、即将到店页） |
| `title_rate` | 顾客打分或撤销（props：title_id、stars，0 为撤销；C-03、结账后打分弹窗）；S16 |
| `placement_start` | 点击登记在桌（props：扫码还是列表选择） |
| `service_call_click` | 呼叫服务（props：类型） |
| `reservation_start` / `party_join_click` | 开始创建预约 / 点击加入拼团 |
| `membership_view` / `topup_view` | 查看会员产品 / 充值页 |
| `report_share` | 生成个人报告分享图 |
| `channel_open` | 通过渠道链接或小程序码进入（props：channel 渠道编号）；S13a |
| `staff_action` | 店员端主要按钮（props：动作名、page_id）；用于统计操作步数 |

新增事件时先改本表和后端 `app/dat/schemas.py` 的 `EVENT_NAMES`，并升级 DAT-04 指标字典中受影响的定义。S9a 已接入除 `coupon_select`、`report_share` 外的全部事件；`staff_action` 的动作：register、quick_add、checkout、claim_ticket、handover。

## 4. 关键漏斗

| 漏斗 | 步骤 |
|---|---|
| 绑定 | `scan_open`（桌位）→ `page_view` C-05 → `bind_confirm_click` → 后端 `SEAT_BOUND` |
| 扫订单码支付 | `scan_open`（订单码）→ `page_view` C-07 → `order_pay_click` → 后端 `ORDER_PAID` |
| 登记在桌 | `placement_start` → 后端 `GAME_PLACED`（同时比较扫码和列表选择的占比，用于 ADR 0006 的复审） |
| 预约 / 拼团 | `reservation_start` → 后端 `RESERVATION_CREATED`；`party_join_click` → 后端 `PARTY_JOINED` |

前端事件和后端事件通过 `user_id` 和时间窗口关联，不要求一一对应。

## 5. 保留

原始埋点保留 13 个月（可配置），之后只保留按营业日汇总的结果。

## 已确认的实现细则（2026-12-06 用户复核）

实现时按默认值先做、经用户复核确认的细则（原 open-questions 第 59、60、61 条）。

| 切片 | 问题 | 规则 | 实现位置 |
|---|---|---|---|
| S9a | 埋点的扫码与 NFC | 分成两种入口：二维码链接不带参数，记 `entry=qr`；写进 NFC 标签的链接带 `?via=nfc`，记 `entry=nfc`（nginx 只透传 via=nfc）。NFC 读取在小程序里是占位（适配层 `scan.onNfc` 未实现，H5 用模拟）；订单码只有二维码 | `str/gam tag_url`、`hooks/useScanOpen.ts`、`infra/nginx` |
| S9a | 埋点上报不登录也能调 | 每批最多 50 条、字段限长、违规条目丢弃；没有限流（以后在网关加） | `dat/service/tracking.py` |
| S9a | 埋点"设备数"跨天 | 汇总表按天存不同设备数，区间查询按天相加（不跨天去重） | `tracking.summary` |
