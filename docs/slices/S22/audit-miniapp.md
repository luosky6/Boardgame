# S22 多语言逐页审核：小程序（apps/miniapp）

> 审核日期：2026-12-15 · 方法：H5（localhost:10086/m/）以演示店长登录，英文、日文各过一遍：用页面内脚本逐路由扫描残留中文 / 占位符 / undefined / 截断 / 换行，再看截图（手机 375 宽为主，桌面宽度补看），可点开的弹层逐个打开读文字；打不开的页面读源码核对 `t()`，并用脚本扫了 JSX 里漏掉的全角标点 / `join('、')`。 · 状态汇总：通过 54 项，已修复 14 项，待补审 0 项，未能打开 0 项（第二轮补审后；一行里英文 / 日文任一已修复就算已修复）

约定：作品名、规则名、门店名、桌号、楼层名、地图元素标签（入口 / 前台 / 上二楼）、版本名（中文版）、机制名、徽章条件里的机制名、检查模板文字、演示用户名、后端返回的原文都是业务数据，原样显示，不算问题。登录页的演示用户选择列表（演示顾客 / 演示店员 / 演示店长）是开发期模拟登录，不进正式环境。

## 入口与登录

| 页面 / 区块 | 路径或入口 | 英文 | 日文 | 说明 |
|---|---|---|---|---|
| 入口页 | pages/index | 通过 | 通过 | 只做跳转，无文字；未登录跳 C15Login |
| 登录页（C15Login 未登录态）含语言行 | #/customer/C15Login/index | 通过 | 通过 | 清除会话后重新登录验证；语言行可切换三种语言 |
| 微信登录 › 选择演示用户 | 登录页按钮 | 通过 | 通过 | 开发期模拟，列表为演示用户名（数据） |
| 我的资料（C15Login 已登录态） | #/customer/C15Login/index | 通过 | 通过 | |
| 底部标签栏 · 顾客 / 店员 / 店长 | TabBar | 通过 | 通过 | 店员「收款核销」en 两行、ja 两行（会計と利用処理），不溢出，保留 |
| 语言选择弹层 | 顾客「我的」语言行 | 通过 | 通过 | 三个语言名本身不翻译 |
| 会员码弹层 | 「我的」›出示会员码 | 通过 | 通过 | |

## 顾客包

| 页面 / 区块 | 路径或入口 | 英文 | 日文 | 说明 |
|---|---|---|---|---|
| C01Home 首页（楼层页签、三格统计、地图、图例） | #/customer/C01Home/index | 已修复 | 通过 | 问题：英文下楼层页签和地图桌签出现「2F 二: 楼」「1F 1F」。原因一：`tt()` 的模板匹配把词条 `{{day}}{{rule}}`（两个占位符紧挨）当成万能模板，把任何文字拆开；二：楼层名译成 1F 后和楼层码重复。修复：packages/i18n/src/index.ts（跳过占位符紧挨的词条）、packages/store-map/src/index.ts 与 customer/C01Home/index.tsx（楼层名译后与楼层码相同就不再重复写）、locales/audit-fixes.ts（二楼 / 三楼词条）。手机窄屏已看 |
| C01Home › 点桌位详情 / 不在地图上的桌位 | 地图气泡 | 通过 | 通过 | |
| C02Games 桌游库首页（搜索、筛选条、即将到货、新到、热门） | #/customer/C02Games/index | 通过 | 通过 | 卡片标题省略号为作品名（数据）；预计发货日期英文原先写成 2027/3/15 与 2027-3-15（月日未补零，两处不统一），已修复：services/arrival.ts 非中文补零（中文输出不变，test/arrival.test.mjs 同步），现为「Ships 2027/03/15」「Expected to ship 2027-03-15」（浏览器已验） |
| C02Games › 筛选展开 | 「Filter ▾」 | 通过 | 通过 | 机制名是数据（合作 / 推理…） |
| C19AllGames 全部桌游 | #/customer/C19AllGames/index | 通过 | 通过 | |
| C20Upcoming 即将到店（全部 / 众筹 / 在路上页签） | #/customer/C20Upcoming/index | 通过 | 通过 | |
| C03Game 桌游详情（评分、库存、规则摘要） | 从 C19 点进 | 通过 | 通过 | 手机宽度已看；规则摘要为数据；有在架 / 在桌库存的作品状态未单独打开 |
| C04Wishlist 想玩清单（空状态） | #/customer/C04Wishlist/index | 通过 | 通过 | |
| C10Party 预约页签 | #/customer/C10Party/index | 通过 | 通过 | |
| C10Party 拼团页签（大厅、我的拼团） | 「Group play / 募集卓」 | 已修复 | 已修复 | 问题：拼团卡片上的状态（已结束）和经验要求（经验不限）日文下显示中文原文。修复：components/PartyCard/index.tsx（`t(PARTY_STATUS[...])`、`t(EXPERIENCE[...])`） |
| ReserveNew 新建预约（日期条、开始时间、时长、人数、想玩） | #/customer/ReserveNew/index | 通过 | 通过 | 底栏摘要「Today 19:00 – 22:00 · 4 people」在 375 宽下折成两行，可读，未改 |
| PartyNew 发起拼团 | #/customer/PartyNew/index | 通过 | 通过 | |
| PartyDetail 拼团详情（未加入 / 已加入、成员列表、加入 / 退出、退出确认框、分享） | #/customer/PartyDetail/index?id= | 通过 | 通过 | 补审：用 API 以演示顾客发起拼团（明天 19:00，3~5 人），演示店长加入、看退出确认框。窄屏英文「1 joined · 3-5 players」「2 more needed」折两行、可读；昵称是数据。主办方视角（取消拼团）未单独登录看，源码走 t()。审后已取消该拼团 |
| C11Me 我的（会员卡、统计、菜单、退出） | #/customer/C11Me/index | 通过 | 通过 | 昵称「演示店长」为数据 |
| C12Member 会员中心（储值、会员卡） | #/customer/C12Member/index | 通过 | 通过 | 会员卡名为数据；购买弹层是写操作，未点 |
| C13Bills 我的账单（列表、账单详情：订单行、支付、退款） | #/customer/C13Bills/index | 通过 | 通过 | 补审：新数据行按码翻译（时长费、打折、抹零），日文窄屏列表的「支付済み · 返金済み」折两行、可读。旧数据（无码）见下一行 |
| C13Bills 旧数据（没有说明码）/ OrderPanel 回退 | 演示顾客的 20 条 12-07 旧订单 | 已修复 | 已修复 | 用演示顾客的旧订单看：时长费、券行（Coupon (冒烟减1元0dcf)）、储值支付折扣、充值行走 tt() 回退，中文与原文一致。**已修复**：旧充值行日文 / 英文显示成「¥300（赠送 ¥30）」币种符号和其它金额（CN¥）不一致，`lineText` 对无码的充值行解析原句后按 TOPUP 码显示（apps/miniapp/src/services/orderLine.ts、apps/admin-web/src/orderLine.ts 同步，order-line 单测加一例）。券名「冒烟减1元…」是数据。折扣 / 会员优惠 / 退款行：新数据里造了打折、抹零、退款，会员优惠与取消券行只靠单测 |
| C14Data 我的数据（时间与来访、偏好、报告列表） | #/customer/C14Data/index | 已修复 | 通过 | 问题：英文「SatAfternoon」「2026-12Report」缺空格；偏好机制、搭子列表用中文顿号 `、` 拼接。修复：customer/C14Data/index.tsx（英文补空格，`join(t('、'))`） |
| C14Data › 报告页（?period=） | 报告列表点「View ›」 | 通过 | 通过 | 只读源码核对（演示数据点不进） |
| C16Coupons 我的优惠券（空状态） | #/customer/C16Coupons/index | 通过 | 通过 | |
| C17Rentals 我的租借（空状态） | #/customer/C17Rentals/index | 通过 | 通过 | |
| C18Matches 我的对局（空状态） | #/customer/C18Matches/index | 通过 | 通过 | 「一起玩」列表已改 `t('、')` |
| C21Points 我的积分（余额、兑换、邀请、规则、明细） | #/customer/C21Points/index | 已修复 | 通过 | 问题：英文「Earn 1 pts per ¥1」单数和币种符号（应为 CN¥）。修复：locales/customer-b.ts（9 条积分词条改单复数，¥ 改 CN¥） |
| C22Badges 我的徽章（概览、已获得、未获得） | #/customer/C22Badges/index | 已修复 | 通过 | 问题：英文「1 days to go for 「Regular」 Silver tier」单复数不对、用了日文括号。修复：customer/C22Badges/index.tsx（单位按数量变单复数，英文用 “” 引号）、locales/customer-b.ts（天 / 款 / 次 单复数）。徽章条件中的机制名（推理 / 合作）是数据 |
| C22Badges › 徽章详情弹层 | 点徽章 | 通过 | 通过 | |
| C05Table 桌位（未开台 / 选择访客编号 / 就是我确认框） | #/customer/C05Table/index?token= | 通过 | 通过 | 补审：用 API 给 T8 发桌码、入桌登记后打开。未开台、已开台选编号、确认框都看了；桌型名「大桌」是数据。**已修复（全局）**：确认框（`confirm()`）按钮 H5 下是中文「取消 / 确定」，改为按语言传词条（adapters/platform/index.ts，微信小程序不传、由系统按手机语言显示）；日文按钮用短写法（H5 限 4 个汉字，kana 按汉字算），英文确认框正文被 break-all 从单词中间断开，app.scss 加 `.taro-modal__text` 规则。已绑定时直接跳 C06 |
| C06Play 在桌中（计时卡、本桌桌游空状态、我的点单、呼叫 / 撤回） | C05 绑定后 | 通过 | 已修复 | 补审：计时中、有点单、呼叫后状态「Pending」与撤回确认框都看了。日文「会計はフロントで会員コードをご提示ください」在窄屏被折出孤字「い」，缩短为「…会員コードをどうぞ」（locales/customer-a.ts）；4 个呼叫按钮在 375 宽下英文「Rules explanation」、日文「スタッフ呼び出し」折成两行，可读，保留。本桌有桌游的状态没造（需要扫盒子码） |
| C07Pay 支付（报价中：时长费 / 打折 / 抹零行、储值价、微信支付、模拟支付弹窗） | 结账后的支付码 | 已修复 | 通过 | 补审：新数据（带说明码）英文 / 日文行都按码翻译，「Discount (pay 90%)」「割引（90%支払い）」「端数切り捨て」正确。**已修复**：H5 模拟支付弹窗按钮英文「Succeeded」超过 Taro 对按钮文字的限制（8 个英文字符），导致英文下点微信支付直接报「操作失败」，改用短词条「Pass / Fail」「成功 / 失敗」（adapters/pay/mock.ts、locales/audit-fixes.ts，ctx=btn）。优惠券行、会员优惠行需要券 / 会员数据，未造，源码核对走 byCode |
| C08PayResult 支付结果（已付清） | C07 支付后 | 通过 | 通过 | 补审：付清状态看了。处理中 / 失败状态未能触发（模拟支付立即成功），读源码均走 t() |
| C09Order 点单（分类、加减、提交） | C06 进入 | 通过 | 通过 | 补审：商品名与分类名「饮料（演示）」是数据；底栏「今回 0 点」「今回 N 点」正常 |
| InviteConfirm 加入员工 | #/customer/InviteConfirm/index | 通过 | 通过 | 只看到「已是员工」状态；邀请有效 / 失效状态未能触发 |

## 店员包

| 页面 / 区块 | 路径或入口 | 英文 | 日文 | 说明 |
|---|---|---|---|---|
| S01Tables 桌台（地图 1F / 2F、列表） | #/staff/S01Tables/index | 通过 | 通过 | 地图元素标签（入口 / 前台 / 上二楼 / 包厢 A）为数据；T8 同时显示 Available 与 Disabled 是桌台状态与停用标记并列，非翻译问题 |
| S01Tables › 桌位弹层（加人 / 加桌游 / 点单 / 移桌 / 改开始时间 / 呼叫记录 / 详情 / 结账） | 点桌位 | 通过 | 通过 | 「Move / merge / split」按钮在 4 列网格里占三行，可读 |
| S02Register 入桌登记 | 桌位弹层 › Check-in | 通过 | 通过 | 扫会员码为适配层，未触发 |
| S03Session 桌台详情（玩家、操作条、时间线） | 桌位弹层 › Details | 通过 | 通过 | 补审：有 2~3 名玩家、已绑定会员、选中后操作条（结账 / 按离开时间结账 / 改开始时间 / 移除）、时间线，英文日文都看了；日文「テーブル移動 / 合併 / 分割」按钮折两行、可读 |
| S03Session › 选玩家后的操作条与弹层（移桌、改开始时间、移除、核销、按离开时间结账） | 「Select all」 | 已修复 | 通过 | 问题：英文「New start time：02:27」「Actual leave time：Now」带全角冒号。修复：components/SeatOps/index.tsx（改用 `{{label}}：{{value}}` 词条）、locales/audit-fixes.ts |
| S05Games 桌游（在架 / 在桌 / 待归位…） | #/staff/S05Games/index | 通过 | 通过 | 版本名「中文版」为数据 |
| S06Copy 库存详情（标签、配件、位置历史） | S05 点任一库存 | 已修复 | 已修复 | 问题：操作按钮（登记在桌 / 送检 / 送修 / 发起配件检查）英文被固定高度压成三行溢出；标签行用了全角空格；版本括号用全角。修复：staff/S06Copy/index.scss（按钮最小高度改自适应）、index.tsx（括号走词条、全角空格换成普通空格） |
| S06Copy › 登记在桌 / 送检 / 送修弹层 | 操作按钮 | 通过 | 通过 | 送检 / 送修会改库存状态，只打开未提交 |
| S07Checkout 收款核销（空状态） | #/staff/S07Checkout/index | 通过 | 通过 | 源码里「跨桌：」列表已改 `t('、')` |
| S07Checkout 结账单（报价中：玩家、订单明细、储值价、收款方式、调整价格） | S03 › 结账 | 已修复 | 通过 | 补审：英文「Ends 11:28(now)」缺空格，词条「（现在）」英文改为带前导空格 ' (now)'（locales/staff-a.ts）。订单明细时长费按「x 小时 y 分」显示（店员用），打折 / 抹零行按码翻译，日文英文都对；商品行名是数据。优惠券 / 会员优惠 / 储值行与 OrderPanel 同一函数，用旧数据和单测覆盖 |
| S08Messages 消息中心 › 工单页签顶部通知列表 | #/staff/S08Messages/index | 通过 | 通过 | 补审：通知标题按模板翻译（呼叫 / 教学 / 规则讲解 / 清理 / 结账协助 / 交接 / 异常），日期按语言（Dec 15, 11:27 / 12月15日 16:48）；未读红点（造数据后从「更多」点铃铛进入，2 条红点，加粗）正常，铃铛红点进入后清零；超过 5 条出现「View all 15 notifications / すべて表示（17件）」，展开后有「Collapse」；点异常类通知跳到「异常」页签。注意：停留在本页时新通知会被实时刷新立刻标记为已读，不出红点，属预期。服务单卡片里的库存编号 + 作品名（G0002-V01-C003 · 龙与地下城）是数据 |
| S09More 更多（扫码、功能入口、常设平板模式） | #/staff/S09More/index | 已修复 | 已修复 | 问题：日文下入口卡片副文字过长，撑宽网格导致右列被挤出屏幕。修复：staff/S09More/index.scss（网格列 `minmax(0,1fr)`，卡片高度改最小高度，副文字最多两行） |
| S10Reservations 预约与拼团（预约页签） | #/staff/S10Reservations/index | 通过 | 通过 | |
| S10Reservations › 代理预约弹层 | 「Book for guest」 | 通过 | 通过 | |
| S10Reservations › 拼团页签 | 页签 | 通过 | 通过 | 空状态 |
| S10Order 店员代点单（未结算订单空状态 / 有一条 / 取消原因输入、商品选择） | 桌位弹层 › Order | 通过 | 通过 | 补审：加一杯咖啡后出现未结算订单行，点「Cancel / キャンセル」出现原因输入框与「Confirm cancel / キャンセルを確定」「Back」；顶栏标题带玩家称呼。商品、分类名是数据 |
| S11Checklist 每日检查 | #/staff/S11Checklist/index | 通过 | 通过 | 检查项文字为模板数据 |
| S12Handover 交接班 | #/staff/S12Handover/index | 通过 | 通过 | 审核时点过「交班」，已用「撤回」恢复，演示库里留有一条已撤回记录 |
| S13Register 快速登记 | #/staff/S13Register/index | 已修复 | 通过 | 问题：日文下「本日の登録」标题与右侧提示三段挤在一行。修复：staff/S13Register/index.scss（提示允许换行并靠右） |
| S14Work 我的工作记录（今天 / 7 日 / 30 日） | #/staff/S14Work/index | 通过 | 通过 | |
| S15Rentals 租借管理 | #/staff/S15Rentals/index | 已修复 | 通过 | 问题：租借详情「作品（编号）」用全角括号（英文下显示 （））。修复：staff/S15Rentals/index.tsx 改走 `{{title}}（{{n}}）` 词条。租借详情 / 验收弹层需要在租借中的库存，未能触发 |
| S16Inspections 配件检查（空状态） | #/staff/S16Inspections/index | 通过 | 通过 | 检查中的配件清单需要进行中的检查，未能触发 |
| S17Redeem 积分兑换核销 | #/staff/S17Redeem/index | 通过 | 通过 | 输入非法兑换码的校验提示为 6 位数字提示，已看 |
| AdminLoginConfirm 后台登录确认（确认页 / 已拒绝 / 无效二维码） | #/staff/AdminLoginConfirm/index?text= | 通过 | 通过 | 补审：用 POST /iam/admin-login/tickets 生成二维码文本后打开；确认页、点「拒绝」后的结果、无效二维码三种状态都看了。「Manager · 演示店长」里姓名是数据，角色名已翻译（日文「店長」） |
| IdentityResult 扫码结果 | #/staff/IdentityResult/index | 通过 | 通过 | 只看到「验证失败」状态 |

## 店长包

| 页面 / 区块 | 路径或入口 | 英文 | 日文 | 说明 |
|---|---|---|---|---|
| M01Overview 今日总览 | #/manager/M01Overview/index | 通过 | 通过 | 手机宽度已看 |
| M02Games 桌游 | #/manager/M02Games/index | 通过 | 通过 | 别名列表分隔符已改 `t('，')` |
| M02Games › 添加作品弹层（集石导入） | 「+ Add title」 | 通过 | 通过 | |
| M03Members 会员（查询） | #/manager/M03Members/index | 通过 | 通过 | 查到会员后的详情需要真实用户编号，未能触发 |
| M04More 全部功能（含「电脑」角标、模式切换） | #/manager/M04More/index | 通过 | 通过 | |

## 追加：后端原因 / 提示按码显示（2026-12-15）

后端新增说明码 + 参数（`reason_items` / `warning_items` / `details.at`），前端按码翻译，没有码回退 `tt(原文)`，中文与原文逐字一致。验证用演示店长、演示顾客：演示顾客入桌登记在 T8（计时中）、给演示店长发 T8 预约预留，用页内脚本读弹层 / 提示条文字（提示条一闪而过，用 MutationObserver 抓取）。

| 页面 / 区块 | 路径或入口 | 英文 | 日文 | 说明 |
|---|---|---|---|---|
| C11Me 注销被拦下 · 计时中 | 演示顾客（在 T8 计时）›「我的」›注销账号›确定 | 通过 | 通过 | 「Your timer is still running. Please check out at the front desk before deleting your account.」「タイマーが作動中です。先にフロントで会計してからアカウントを削除してください。」。英文窄屏弹窗里单词被 break-all 从中间断开（「ch eck」），是已知的确认框样式问题，非本次引入 |
| C11Me 注销被拦下 · 仍是员工 | 演示店长›「我的」›注销账号›确定 | 通过 | 源码核对 | 英文已看：「You are still a staff member. Ask the store manager to remove your staff access first.」；日文用同一机制（单测覆盖三语），未再登录一次 |
| S06Copy 登记在桌 · 扩展没有基础版提示 | 店员›库存详情›登记在桌›T8（璀璨宝石：城市扩充，库存 G0020-E01-V01-C001） | 通过 | 通过 | 提示条：「This is an expansion for “璀璨宝石”, but the base game is not registered at this table yet.」「これは「璀璨宝石」の拡張です。このテーブルにはまだ基本セットが登録されていません。」，作品名原样。S05Games、C03Game 用同一函数（placeWarnings），C03 顾客本桌登记需要扫盒子码，没有单独走 |
| S06Copy 登记失败 · 库存状态不能登记 | 页面已打开（在架），再用接口把库存改成检查中，然后点 T8 | 通过 | 通过 | 「This copy cannot be placed at a table (status: Inspecting).」「この在庫はテーブルに登録できません（状態：点検中）。」，由 `errorText` 按 `details.status` 拼；中文仍是后端原文 |
| S02Register 桌被预约预留 · 二次确认 | 店员›桌位 T8›入桌登记›登记并开始计时（不关联预约） | 通过 | 通过 | 「This table is reserved at 17:54 (4 players). Continue check-in?」「このテーブルは17:54に予約済み（4名）です。登録を続けますか？」，时间取后端 `details.at`（与原文同一格式），人数按数量单复数 |
| 停用桌位被拒（STR_TABLE_IN_USE）、绑定被欠款拦下（SES_BIND_BLOCKED） | 后台桌位 / 店员入桌绑定 | 源码核对 | 源码核对 | 这两处本来就是错误码 + 固定一句话，只补了 `packages/i18n/src/errors.ts` 译文，经 `translateError` 显示；没有造「桌上有人时停用」「有欠款的顾客」的数据 |
| 后台 优惠券 › 发出的券 › 原因列 | 后台 /admin/rules › 优惠券（后台，顺带验） | 通过 | 通过 | 新兑换的券按码显示「Points redemption: 满50减10券」「ポイント交換：满50减10券」；旧券（没有码）经 `tt()` 回退得到同样译文。自动化发券的码（AUTOMATION）只有单测，没有造规则触发 |

造的数据与恢复：演示顾客在 T8 入桌登记（审后已移除玩家，T8 空闲）；T8 的预约预留（已取消）；库存 G0020-E01-V01-C001 来回登记 / 改检查中（已恢复在架）；演示顾客兑换了 1 张「满50减10券」（券已作废，积分 +100 恢复为 410，账上留有兑换与调整两条记录）。开发库执行了 `make migrate`（0051 券来源说明码）。

## 本次修改的文件

- packages/i18n/src/index.ts、packages/store-map/src/index.ts
- apps/miniapp：customer/C01Home、customer/C14Data、customer/C22Badges、components/PartyCard、components/SeatOps、components/GameBlocks、services/shop.ts、staff/S02Register、S06Copy（tsx + scss）、S07Checkout、S09More（scss）、S13Register（scss）、S15Rentals、manager/M02Games、customer/C18Matches；locales/customer-b.ts、locales/audit-fixes.ts（新建）
- 第二轮补审：apps/miniapp/src/services/arrival.ts（+ test/arrival.test.mjs）、adapters/platform/index.ts、adapters/pay/mock.ts、adapters/auth/mock.ts、app.scss、services/orderLine.ts（+ test/order-line.test.mjs）、apps/admin-web/src/orderLine.ts；locales/staff-a.ts（「（现在）」）、customer-a.ts（会计提示日文）、audit-fixes.ts（按钮词条）

## 补审（2026-12-15 第二轮）造的数据与恢复

- 给演示店 T8 桌发了新桌码（旧桌码作废，T8 无人使用）；入桌登记两次（2 人、3 人），演示店长绑定 T8-01、T8-03；点单（柠檬茶、矿泉水、咖啡）、结账两张单（O20261215-0001、-0002）：打折 90%、抹零，微信支付（模拟）付清，其中 -0002 退款 CN¥10；演示顾客发起一个拼团（审后已取消）；造了若干店员工单（备注「audit」，审后已全部取消）；生成并拒绝 / 放着过期两个后台登录二维码。
- T8 桌审后空闲，没有卡死的会话或未结清的单。因为开发库的迁移落后，先执行了 `make migrate`（0050 订单行说明码）。
- 本轮另发现并修复：确认框按钮是中文（全局）、英文下模拟支付直接失败（Taro H5 对按钮文字的长度限制）。

## 遗留

- 没有造的状态：会员优惠 / 取消券 / 退款说明里的「取消…」行（只有单测）、C06 本桌有桌游状态（需要扫盒子码）、拼团主办方视角、C08 处理中 / 失败状态；桌面宽度只在上一轮看了总体，本轮补审页面只看了手机宽度。
- 图书馆作品的版本名「中文版 / 英文版」、机制名、地图元素标签在英文 / 日文界面仍是中文（业务数据）。如果希望常用值翻译，需要业务上定一份词表，再在显示处用 `tt()`。
- 日文 H5 确认框按钮用「取消 / OK」，英文「Cancel / OK」；微信小程序里不传按钮文字，由系统按手机语言显示。
