# 模块接口

> 状态：**已冻结 v1**（议程 D4，2026-12-05；2026-12-06 按 core-flow v2 修订 SES、TXN 接口说明；S5a 按实现校准；S7a RSV 接口与 SES 预约注册口；S8a OPS、PLT 通知与实时；S8b OPS 清单与登记；S9a DAT 与各模块只读统计接口；S9b 个人数据接口；S9c 质量与导出接口） · 更新：2026-12-30 · 关联：全部模块 · SPEC §7
> 这里列的是**模块之间**调用的公开 service（Python 层面），不是给前端的 HTTP API。HTTP API 由各模块的路由层提供，契约见 OpenAPI。
> 模块的职责见 [overview.md](overview.md) §3，事件见 [events.md](events.md)。

## 1. 规则

- 一个模块只能 import 其他模块的 `service` 包（ADR 0002），由 import-linter 检查。
- 本文件列出的方法就是该模块的全部公开接口；新增方法时先改本文件。
- 公开方法的参数和返回值使用只读的数据对象（DTO），不返回 ORM 对象。
- 同一个 HTTP 请求内的同步调用共享同一个数据库事务。
- **依赖方向不能成环。** 需要反方向通知时，一律用事件。

## 2. 依赖方向

```
PLT ◄── 所有模块（审计、通知、配置、幂等、outbox）
IAM ◄── STR
SES ──► STR、IAM、TXN
TXN ──► STR（只读桌型）、MBR
MBR ──► STR、IAM、PLT。画像、徽章、积分依赖 MBR 自己定义的协议，应用启动时注入实现（S50）
GAM ──► STR、SES（在桌登记时查询并锁住桌位会话、查顾客所在的桌；释放经 `TABLE_RELEASED` 事件通知 GAM，S6）
RSV ──► STR、IAM、GAM（想玩的作品名）、TXN（押金订单、欠款）、PLT（通知端口）、SES（只在启动时注册预约查询与到店关联，S7a；S7b 起包括拼团）
OPS、DAT ──► 只订阅事件，必要时只读调用其他模块
IOT ──► GAM（在桌登记接口）
RUL ──► PLT、IAM、STR（营业日）、GAM（在桌桌游、版本编号）、SES（本人是否在桌）、TXN（公开价格，S26）
AGT ──► RUL（基础查询、规则问答、费用账本协议）、SES、GAM、RSV、MBR、OPS、STR 的只读接口；没有模块依赖它（S27a，ADR 0014）。
      RUL 的费用记在 AGT 的账本里：RUL 只定义协议 `CostLedger`，AGT 启动时注册实现（依赖倒置，不成环）
```

## 3. 各模块对外接口

### PLT 平台

| 方法 | 用途 |
|---|---|
| `audit.record(actor, action, target, reason, before, after)` | 写审计日志 |
| `events.publish(event)` | 在当前事务内写 outbox |
| `notify.send(user_ids, template, data)` | S7b：通知端口（订阅消息，经适配器 `NOTIFY_PROVIDER`；mock 只在日志记模板和人数、内存里留给测试）。尽力而为，失败只记日志；在事件订阅者里调用，不在业务事务里。站内、平板通道见下两行 |
| `notify.notify_staff(template, title, payload, staff_id=None, bot=False)` | S8a：店员站内通知（全体或某人），`bot=True` 同时发群机器人（工单、异常是否发由 `plt.notify` 决定，S28d；适配器 `GROUP_BOT_PROVIDER`，mock / wecom 占位，ADR 0008）；提交后广播 `notifications` 信号 |
| `realtime.broadcast_after_commit(session, kind)` | S8a：进程内广播"某类数据变了"（board / tickets / exceptions / notifications），`GET /plt/stream` 以 SSE 推给店员端；多进程部署需换成 PG LISTEN/NOTIFY，见 open-questions |
| `config.get(store_id, key, at)` | 读取某时刻生效的配置版本 |
| `config.publish(session, key, value, ...)` | 发布新版本：同一个键排队；请求带了旧版本 → 409（S28e） |
| `llm_price.get_price(session)` → `LlmPrice` | S28d：模型单价（`plt.llm_price`），RUL 规则问答和 AGT 门店助手共用；`cost_micro(...)` 算费用。原来两处设置里的单价字段停用 |
| `dicts.label(...)` / `labels(...)` / `ensure_active(...)` | S28c：数据字典——取类型里某个值或全部值的中文名称（通知、助手用）；写入团购平台、采购渠道、维护类型时校验值存在且启用（编辑旧记录可保留原来的停用值） |
| `idempotency.run(scope, key, fn)` | 接口幂等包装 |
| `system.status()` / `system.retry_failed(actor, reason)` | S10b：M-13 系统状态（环境、适配器、迁移版本、定时任务、投递积压；不返回错误原文）；把已放弃的事件重新投递（审计）。只在 PLT 自己的接口里用 |
| `audit.export_csv(actor, 筛选)` | S10b：M-12 导出（最多 5000 行，不含变更前后内容，导出本身记审计） |

### IAM 身份

| 方法 | 用途 |
|---|---|
| `get_user(user_id)` / `get_users(ids)` | 用户基本信息（不含手机号） |
| `resolve_credential(token)` | 凭证 → user_id |
| `wechat_openid(user_id)` | S32：用户在当前小程序的 openid，只给 TXN 下单用；不得写进日志和事件 |
| `get_staff(user_id, store_id)` | 当前用户的员工身份和权限点 |
| `has_permission(staff_id, permission_code)` | 权限判断 |
| `staff_names(ids)` | S8a：员工显示名（工单负责人、异常关闭人），没有显示名时为"店员" |
| `permission_label(code)` / `verify_permission_catalog()` | S28b：只给 `app.main` 用——把权限点显示名注册给 core 的权限守卫；启动时核对权限点表与代码清单 |

### STR 门店

| 方法 | 用途 |
|---|---|
| `get_table(table_id)` / `list_tables(store_id)` | 桌位档案和 `service_status` |
| `resolve_table_tag(token)` | 桌位二维码 / NFC → table_id |
| `get_shelf_zone(zone_id)` | 货架信息 |
| `business_day(at)` / `day_bounds(first, last)` / `day_resolver()` | 营业日换算；营业日范围的 UTC 时间窗；批量把时刻换成营业日（S5d 报表、对账） |
| `get_layout()` / `save_layout(LayoutIn, actor)` | S10b：门店地图（公开读，只有几何和桌位 / 货架 ID）；整张图替换保存（S14b 起楼层和元素一起）。GAM 在店状态读它 |

### SES 营业会话

| 方法 | 用途 |
|---|---|
| `get_open_session(table_id)` | 桌位当前未关闭的会话（无则返回空） |
| `get_session(session_id)` | 会话及玩家摘要 |
| `get_active_seat(user_id)` | 用户当前计费中的玩家 |
| `is_user_at_table(user_id, table_id)` | 用户是否在这张桌绑定了计费中的玩家 |
| `get_active_seat(user_id)` | 用户绑定的计费中玩家（含所在桌）；GAM 用它确定顾客登记到哪张桌（S6）；OPS 用它判断顾客能否呼叫（S8a） |
| `billing_sessions()` / `billing_count(table_session_id)` | S8a：仍有人计时的桌会话（含最早开始时间）；某桌会话还在计时的人数。OPS 超时检查用 |
| `lock_open_session(table_id)` | 锁住某桌的 OPEN 会话（FOR UPDATE）并返回 ID；GAM 登记在桌时调用，与释放互斥（S6） |
| `list_active_seats(store_id)` | 计费中的玩家（OPS 超时检查用） |
| `release_if_empty(session, table_session)` | 会话里没有计费中的玩家时释放（S5 结账完成后由 SES 自己调用） |
| `register_bind_check(fn)` | 绑定前的检查钩子，返回错误时 409 `SES_BIND_BLOCKED` |
| `table_states()` | S10b：桌位占用状态 `{table_id: BUSY / HELD}`（有未关闭会话 / 预约预留中），不含人；GAM 在店状态用 |
| `register_reservation_links(held, check, mark)` / `HeldInfo` / `RESERVATION` / `PARTY` | S7a：RSV 启动时注册。`held()` → 预留生效窗口内的桌位 → `HeldInfo`（桌况"已预定"、登记二次确认 409 `SES_TABLE_HELD`）；`check(kind, id)` 登记前预检；`mark(kind, id, table_session_id, actor)` 在登记的同一事务里标记到店。S7b：kind 区分预约和拼团（登记 body 的 `reservation_id` / `party_id` 二选一）。SES 不 import RSV（RSV 经 GAM 已依赖 SES，避免成环） |
| `start_checkout` / `cancel_checkout` / `renew_quote` / `get_checkout` / `list_open_checkouts` | 结账单（S5a，店员接口调用） |
| `close_with_debt` / `write_off` | 代结账转欠款、登记坏账（S5a） |

SES 也向 STR 注册"桌位正在使用不能停用"、向 IAM 注册"正在计时不能注销"的检查（TXN、MBR、RSV、GAM 也在各自的 `hooks.py` 登记注销检查；给用户新增订单、余额、玩家、预约、租借前先调 `iam.require_user` 或 `iam.hold_user`，和注销互斥，S39），并注册"有欠款不能绑定"（调用 `txn.has_outstanding_debt`，R18）和 `ORDER_PAID` 的订阅者 `ses.checkout`（结账订单付清 → 关闭玩家、完成结账、释放桌位），都在 `app/ses/hooks.py`。依赖方向始终是 SES → TXN：TXN 不知道 SES 的存在。

### GAM 桌游资产

| 方法 | 用途 |
|---|---|
| `get_copy(copy_id)` / `resolve_asset_tag(token)` | 库存信息；标签 → 库存公开信息（S3 已实现） |
| `list_placements(table_id=None)` / `my_placements(principal)` | 当前在桌记录（店员）；顾客所在桌的在桌桌游（不含登记人）（S6） |
| `place(copy_id, PlaceIn, actor)` | 登记在桌 / 改桌；返回扩展兼容提示（S6；IOT 以后也调用，登记人类型 RFID） |
| `reshelve(ReshelveIn, actor)` / `to_reshelve_count()` | 批量归位；待归位数量（S6） |
| `edition_by_code(code)` / `title_covers(ids)` | S24a：版本编号 → 版本、作品 ID，作品封面，RUL 用；`list_placements` 同时返回 `edition_id` |
| `copy_labels(copy_ids)` | S8a：库存的"编号 · 作品名"，归位工单显示用 |
| `set_manifest` / `add_record` / `update_record` | 配件清单、维修记录（S6） |
| — | 随换桌移动不提供接口：GAM 订阅 `TABLE_RELEASED`（带 `moved_to_table_id`）自己处理（S6） |
| `get_title(title_id)` / `search_titles(...)` | 作品目录（S3 已实现；顾客只看到上架作品） |
| `list_copies(...)` / `change_status(copy_id, ...)` | 库存列表与状态（S3 已实现） |
| `issue_tag` / `revoke_tag` | 盒子标签发放与撤销（S3 已实现，后台调用） |
| `preview` / `run_import` | CSV 批量导入（S3 已实现；种子数据也走这里） |
| `floor()` | S10b：在店状态（C-01、M-01）：组合 STR 桌位 / 地图 / 营业时间、SES `table_states`、自己的在桌记录；不含人 |
| `wishlist.*` | S10b：想玩清单（加入、移除、列表）；定时任务 `gam.wishlist.remind`（5 分钟）经 PLT 通知端口发 `WISHLIST_AVAILABLE`；订阅 `USER_DELETED`（`gam.wishlist`）删除 |

### TXN 计费与交易

| 方法 | 用途 |
|---|---|
| `quote(checkout_id, items, actor)` | 生成报价订单（一张结账单一张订单，每个玩家一行）。`items` 是 `SeatQuoteItem`（玩家 ID、访客编号、绑定的用户、分段 `SeatSegment(table_id, start, end)`），由 SES 从玩家时间线推出；TXN 向 STR 查桌型、营业日和打烊时刻，不读 SES 的表。S5b 加 `payer_user_id`（会员价按付款人算时），报价时向 MBR 取权益选卡 |
| `void_order(order_id, reason)` | 作废报价（取消结账、重新报价）；有付款或进行中的线上支付时 409 `TXN_ORDER_HAS_PAYMENT` |
| `create_debt_orders(items)` / `create_write_off_orders(items)` | 代结账转欠款（每个玩家一张 OUTSTANDING 订单）、登记坏账（WRITTEN_OFF 订单） |
| `has_outstanding_debt(user_id)` / `list_debts(user_id)` | 是否有欠款、欠款列表 |
| `get_order(order_id)` | 订单详情 |
| `create_membership_order` / `create_topup_order` / `pay_with_wallet` / `staff_wallet_pay` | S5b：会员卡、充值订单，顾客 / 店员储值支付（走 TXN 自己的接口） |
| `list_versions` / `create_version` / `publish_version` | 价格版本（种子数据用；后台走 TXN 自己的接口） |
| `public_prices()` → `PublicPrices \| None` | S26：当前生效的桌费单价、封顶、起步时长、加班费，RUL 公开显示用；不含版本信息 |
| `catalog()` / `place_product_order(seat: SeatRef \| None, user_id, items, actor)` | S5c：商品目录；点单（SES 校验玩家后调用，传 `SeatRef`：玩家 ID、绑定的用户） |
| `seat_charges(seat_ids)` / `has_pending_charges(seat_id)` | 玩家的待结账点单；移除玩家前检查 |
| `create_deposit_order(reservation_id, amount_fen, user_id)` / `deposit_state(s)(order_id)` → `DepositState` | S7a：预约押金订单（来源 RSV_DEPOSIT，不能用储值付）；押金状态（待付 / 已付 / 作废、已退、是否没收、是否正在支付） |
| `void_unpaid_deposit` / `refund_deposit` / `forfeit_deposit` | S7a：未付作废（正在支付时 409 `TXN_PAYMENT_IN_PROGRESS`）；已付全额原路退回（系统操作）；没收（记 `forfeited_at`，日报计入收入） |

### MBR 会员

[S50](../slices/S50/spec.md) 的依赖方向为 TXN → MBR。TXN 付清时同步调用 MBR。MBR 不导入 TXN，也不经 SES、GAM 间接导入它。应用通过 `app.member_services.register_member_services()` 注册三个公开 service。单独启动的积分、画像或徽章任务也要先调用这个入口。未注册时调用明确报错。

- 消费积分及退款冲正仍由订单与退款事件触发，处理时通过交易接口读取 `points_basis`。画像与徽章通过 `spend_by_user`、SES 的到店统计和 GAM 的作品与评分统计取数。
- 积分兑换及自动化发券使用 `coupon_template_exists`、`coupon_template_names`、`product_names`、`has_outstanding_debt`、`issue_coupon_system`。扣积分、扣库存与发券共用调用者的数据库事务，失败全部回滚。

| 方法 | 用途 |
|---|---|
| `register_services(txn=..., ses=..., gam=...)` | 注册 MBR 所需的交易、会话、桌游接口，由应用统一装配 |
| `list_products` / `get_product` / `create_product` / `update_product` / `add_benefit_version` | 会员产品与权益版本 |
| `prepare_purchase(user_id, product_id)` → `PurchasePlan` | 下会员卡订单前校验（停售、学生资格），返回售价和权益版本 |
| `activate_from_order(order_id, user_id, product_id, benefit_version_id)` | 付清时开通 / 续费（幂等，按 source_order_id） |
| `benefits_for(user_id, business_day)` → `[MemberBenefit]` / `redemption_counts(ids, day)` / `record_redemptions(order_id, [RedemptionIn])` | 计费时取有效权益、当日已用次数；付清时记核销（幂等） |
| `prepare_topup(amount_fen)` → `TopupPlan` / `credit_topup(user_id, order_id, plan)` | 充值订单校验；付清时入账（幂等键 `topup:<订单>`） |
| `plan_payment(...)` / `pay(user_id, discountable_fen, plain_fen, payment_id)` | 储值支付：锁账户、算折扣和扣款、写流水（幂等键 `pay:<支付>`） |
| `product_discount(user_id, day, for_others)` | S5c：有效卡里最低的商品折扣 |
| `refund_payment(payment_id, amount_fen, refund_id)` | S5c：储值支付退款，按原扣款的本金 / 赠送比例退回（幂等键 `refund:<退款>`） |
| `topup_refund_quote(user_id, order_id)` / `refund_topup(...)` | S5c：充值退款参考金额；扣本金并按比例作废赠送 |
| `membership_refund_quote(order_id, paid_fen)` / `refund_membership(order_id)` | S5c：会员卡退款参考金额（剩余天数比例）；卡置 REFUNDED |
| `balance(user_id)` / `get_settings()` / `is_student(user_id)` | 查询 |
| `ledger_entries(start, end)` / `wallet_totals()` / `memberships_by_orders(order_ids)` | S5d 收入日报用：时间窗内的储值流水、全店储值余额、会员卡订单的有效期（不含个人资料） |
| `member_panel(user_id)` | 店员 / 店长看的顾客面板 |

### RSV 预约与组局

| 方法 | 用途 |
|---|---|
| `held_tables()` / `held_reservation(table_id)` → `HeldReservation` | S7a：预留生效窗口（开始前 `hold_before_minutes` ~ 开始后 `no_show_minutes`）内的桌位预留（经 SES 注册口提供给桌况与登记） |
| `check_arrivable(id)` / `mark_arrived(id, table_session_id, actor)` | S7a：入桌登记关联预约（只限今天的 CONFIRMED，否则 409 `RSV_NOT_ARRIVABLE`） |
| `arrivals()` | S7a：今天待到店的预约（S-02 列表；HTTP 由 RSV 自己的路由提供） |
| `get_settings()` | 预约设置 |
| `parties.*`（模块内） | S7b 拼团：发起、加入、退出、取消、大厅、截止任务；到店关联经 SES 注册口（kind = PARTY），只限今天已成团的，否则 409 `RSV_NOT_ARRIVABLE`。HTTP `/rsv/parties*`、`/rsv/me/parties`、`/rsv/staff/parties`；`/rsv/arrivals` 返回 `{reservations, parties}` |

### OPS 运营（S8a、S8b）

| 方法 | 用途 |
|---|---|
| `get_settings()` / `ensure_default_settings()` | 运营设置 `ops.settings`（工单优先级、超时小时数、流失原因选项、登记可删除分钟、工作记录最长天数） |
| `list_templates()` / `create_template()` | S8b：检查清单模板（种子数据用） |
| — | 工单、异常只由自己的路由和事件订阅驱动，对其他模块不提供写接口 |

OPS 依赖：SES `get_active_seat`（顾客是否在桌）、`billing_sessions` / `billing_count`（超时检查）；STR 桌位列表（取桌号）；IAM `staff_names`；GAM `copy_labels`（"编号 · 作品名"）；S8b 加 GAM `title_names`（教学作品、想玩）、`available_counts`（想玩只在没有在架库存时记），STR `business_day` / `day_bounds`（营业日区间）。

### RUL 规则助手（S24a；S27a 起对 AGT 公开）

| 方法 | 用途 |
|---|---|
| `basic_query(session, BasicQueryIn, principal, network)` → `BasicOut` | S26 基础查询，原样给门店助手分流和工具用 |
| `ask_rules(RuleAskIn, principal, key)` → `RuleMessageOut` | S24a 规则问答，自己管理事务；门店助手的规则工具和 RULE 分流都调用它 |
| `list_games(session, principal, table_id)` / `get_rul_settings()` | 可问的桌游；开关、保留期 |
| `parse`、`topics_in`、`Intent`、`Level` | 意图识别；`topics_in` 给分流判断"一句话问了几类" |
| `CostLedger` / `set_ledger(ledger)` / `BudgetExceeded` | S27a：规则问答的费用账本协议，由 AGT 注册实现；RUL 不再有自己的每日费用表 |
| `list_sources`、`gone_links`、`clean_url`、`blocked_site`、`site_of` | S27f：已保存的规则来源、探链接是否失效、网址检查，门店助手找规则用；保存由店长的浏览器调用 `/rul/sources` |
| `saved_files`、`inspect_pdf`、`add_source_file`、`start_build`、`run_build`、`start_test`、`start_lesson`（S24b 起草讲解，S31 也用于学完测试）、`kb_name`、`BuildStop` | S24c：可用于建库的来源、检查 PDF、登记上传的规则书、开始和执行建库或测试；AGT 的后台任务 `RULE_KB`、`RULE_TEST`、`RULE_LESSON`、`RULE_QUIZ` 调用，RUL 不依赖 AGT |

### AGT 门店助手（S27a）

对其他模块不提供接口。S27b 待确认卡片不调用其他模块的写接口：确认后由用户的客户端调用原接口（幂等键 = 卡片编号）。S27c 经营分析调用 DAT 的只读报表函数（见下节）。用到的只读接口：SES `my_current`、`my_charges`、`get_active_seat`、`board`；GAM `search_titles`、`list_copies`；RSV `my_reservations`、`my_parties`（S27a 新导出）；MBR `points_summary`（S27a 新导出）；OPS `list_tickets`（S27a 新导出）；STR `business_day`。S27d 店长工作台另用：RUL `get_basic_settings`、OPS `list_exceptions`、RSV `list_by_day`、TXN 价格版本结构 `PricingVersionIn`/`PricingVersionOut`（均为 S27d 新导出，只读）、PLT `audit.query`、`audit.record`（删除会话写 `agt.session`）；改设置、价格草稿、工单、异常的卡片同样由浏览器确认后调用原接口。S27e 采购录入另用 GAM `match_titles`（名称查重）、`draft_from_gstone`（读集石）、`norm_name`，都是只读；确认后由浏览器调用 `POST /gam/purchase-orders` 整单入库。后台任务由本模块的调度任务 `agt.jobs`（每分钟）接管。

### DAT 数据（S9a）

对其他模块不提供写接口。对外有 `ensure_definitions()`（指标字典，种子调用）和 `ensure_default_settings()`（`dat.settings`）；S27c 起另给门店助手只读的报表函数 `report_overview`、`report_ops`、`report_channels`、`report_forecast`、`report_payback`、`report_purchase_advice`，与后台报表接口同一口径，权限由调用方按 `dat.report.view` 检查。

DAT 不读别的模块的表，所有业务数字都调用对方的只读统计接口（S9a 新增，只返回统计需要的字段，不含个人资料）：

| 模块 | 接口 | 用途 |
|---|---|---|
| SES | `stat_seats(first, last, window)`、`stat_table_sessions(t0, t1)`、`first_bound_days(user_ids)`；已有 `board()` | 人次、顾客、新客、停留、利用率、曲线；实时桌况 |
| GAM | `stat_placements(t0, t1)`、`sessions_with_placements(ids)`、`available_copies()`、`last_placed_at(ids, before)`；已有 `title_names`、`to_reshelve_count` | 在桌次数、热门、未上桌、周转、在桌覆盖率、待归位 |
| MBR | `redeemed_seat_ids(seat_ids)` | 会员占比 |
| OPS | `live_counts()`、`reshelve_minutes(t0, t1)` | 实时工单和异常数、平均归位时长 |
| TXN | `daily_report`（即 `reports.daily`）、`DailyReport`、`REPORT_MAX_DAYS` | 营收与收款块原样取用 |
| STR | `list_tables`、`business_hours_on`、`day_bounds`、`business_day` | 可营业时长、时间窗 |

S9b 个人数据（顾客只能看自己的）另用：

| 模块 | 接口 | 用途 |
|---|---|---|
| SES | `user_seats(user_id, first?, last?)`、`session_bindings(table_session_ids)`、`users_with_seats(first, last)` | 本人当前绑定的玩家、同桌会话里的其他绑定、报告任务的用户范围 |
| GAM | `placements_for_sessions(ids)`（不含修正类）、`title_profiles(ids)`（名称、难度、机制） | 玩过的桌游与偏好 |
| IAM | `companion_profiles(user_ids)`（只返回开启同伴可见且未注销的）、`deleted_user_ids(user_ids)` | 常一起玩的人；报告任务跳过已注销用户 |

DAT 订阅 `USER_DELETED`，删除该用户的报告快照。

S9c 数据质量与导出另用（只读，不含个人资料）：

| 模块 | 接口 | 用途 |
|---|---|---|
| PLT | `stats.failed_events()`、`stats.failing_jobs()`（只给任务名）、`stats.event_export_rows(t0, t1)` | 质量问题、业务事件导出 |
| TXN | `stat_orders(first, last)` | 订单导出 |
| GAM | `placement_export_rows(t0, t1)` | 在桌记录导出 |
| SES / STR | 已有的 `stat_seats`、`stat_table_sessions`、`list_tables` | 每日覆盖率、玩家明细导出 |
