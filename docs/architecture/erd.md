# 数据模型（ERD）

> 状态：**已冻结 v1**（议程 D4，2026-12-05；S2 补充 IAM / STR 实现表；2026-12-06 §3 按 core-flow v2 改写；S5b §6 MBR 实现表；S7a §7 预约实现表；S8a §8 工单与异常、§9 通知实现表；S8b §8 清单、交接班、登记；S9a §10 指标字典与埋点；S10a §5 自动优惠与优惠券；S11 §1 后台账号密码；2026-12-14 只追加由数据库强制；S27a §12a 门店助手） · 更新：2026-12-22 · 关联：全部模块 · SPEC §7
> 本文件只列**表、关键字段和约束**。完整字段以迁移脚本为准；迁移脚本与本文件冲突时，先改本文件再改迁移。
> 价格、权益的具体结构在 D5 定，这里只放容器字段（`config jsonb`）。

## 0. 通用约定

| 项 | 约定 |
|---|---|
| 模块与 schema | **每个模块一个 PostgreSQL schema**（`iam`、`str`、`ses`、`gam`、`txn`、`mbr`、`rsv`、`ops`、`dat`、`plt`、`iot`），模块只读写自己 schema 中的表 |
| 主键 | `id uuid`，由应用生成 UUIDv7（按时间有序）。业务编号（如 T001、G0001-V01-C001）另存 `code` 列，同一门店内唯一，不作主键 |
| 跨模块引用 | 只存对方的 `id`，**不建外键**；存在性和状态由调用方通过对方的 service 校验。模块内部正常使用外键 |
| 门店 | 所有核心表带 `store_id` |
| 时间 | `timestamptz`，统一存 UTC；字段名以 `_at` 结尾 |
| 金额 | `bigint`，单位为分，字段名以 `_fen` 结尾；禁止浮点 |
| 并发 | 有状态的表带 `version int`，更新时做乐观锁检查；活跃状态的唯一性用**部分唯一索引**保证 |
| 审计字段 | `created_at`、`updated_at`；操作人记在事件和审计日志里，不在每张表上重复 |
| 只追加的表 | 资金流水、审计日志、业务事件、玩家事件：不提供 UPDATE / DELETE，出错用冲正或修正记录。数据库层用触发器 `plt.forbid_modification()` 强制：`plt.audit_log`、`mbr.wallet_ledger`、`mbr.entitlement_redemption`、`mbr.benefit_version`、`txn.order_line`、`txn.payment_allocation` 禁止 UPDATE / DELETE，`mbr.points_ledger` 只禁止 UPDATE（注销时按 privacy §3 删除）；应用的运行时账号也没有这些权限（[ADR 0011](adr/0011-runtime-db-role.md)，迁移 0048、0049） |
| SQL 保留字 | 表名撞到保留字时改名（`app_user`、`store_table`、`sales_order`），API 和代码里仍使用术语表的名字 |

## 1. IAM 身份

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `app_user` | code(U000001), nickname, avatar_url, phone_enc, phone_masked, status(ACTIVE/DISABLED/DELETED), show_in_companions(默认 false), version, deleted_at | 编号来自序列 `iam.user_code_seq`；手机号 AES-GCM 加密存储，另存脱敏结果供店员查看；注销后匿名化，见 [privacy.md](../domain/privacy.md) |
| `wechat_identity` | user_id, app_id, openid, unionid | 唯一 (app_id, openid) |
| `user_credential` | user_id, kind(NFC/QR/CARD/WALLET_PASS), token_hash, status(ACTIVE/REVOKED), issued_at, revoked_at | 唯一 (token_hash) WHERE status=ACTIVE；只存哈希 |
| `staff` | user_id, store_id, display_name, role_id, status(ACTIVE/DISABLED) | 唯一 (store_id, user_id)。店员本身也是用户，可以以顾客身份被登记、绑定玩家 |
| `role` | store_id, code, name, is_preset | 预设：`staff` 店员、`manager` 店长 |
| `role_permission` | role_id, permission_code | permission_code 外键指向 `permission`（S28b）。店长角色不存行，运行时视为拥有代码清单里的全部权限点；其他角色只有 `permission` 里启用、且代码认识的才生效 |
| `permission` | **code**, label, label_en, label_ja, group_name, group_en, group_ja, sort, staff_default, requires_reason, active, version | S28b 迁移 0059（[ADR 0015](adr/0015-permission-menu-tables.md)）：权限点资料，全店通用。只能通过迁移新增；后台只能改名称、分组、排序。启动时与 `app/core/permissions.py` 核对，缺失或停用就拒绝启动 |
| `menu` | **code**, client(ADMIN), placement(SIDEBAR/TOPBAR), path, open_new, title / summary（中英日）, icon, sort, visible, locked, version | S28b 迁移 0059：后台菜单，唯一 (client, path)。只能通过迁移新增；`locked` 的（M-09）不能隐藏、不能改所需权限点 |
| `menu_permission` | menu_code, permission_code | S28b 迁移 0059：有其中任一权限点就显示；没有记录表示所有员工可见。只决定显示，不是安全边界 |
| `auth_session` | token_hash, user_id, kind(APP/ADMIN), created_at, expires_at, revoked_at | 唯一 (token_hash)；只存令牌哈希。APP 小程序会话（默认 30 天），ADMIN 后台会话（默认 12 小时，不是在职员工即失效）（S2） |
| `identity_code` | token_hash, user_id, expires_at | 唯一 (token_hash)；顾客动态身份码，60 秒有效，用它办成一件事后立即删除（S45），过期记录每小时清理（S2） |
| `staff_invite` | store_id, code_hash, role_id, created_by, created_at, expires_at, used_by_user_id, used_at | 唯一 (code_hash)；一次性，用过或过期即失效（S2） |
| `admin_password` | user_id, username, password_hash（scrypt）, must_change, failed_count, locked_until, updated_at | 唯一 (user_id)、(username)；后台账号密码，目前只有内置管理员 admin（S11 §9.1） |
| `admin_login_ticket` | qr_hash, poll_hash, status(PENDING/SCANNED/CONFIRMED/CLAIMED/REJECTED/EXPIRED), user_id, created_at, expires_at | 唯一 (qr_hash)；二维码密钥和轮询密钥分开，看到二维码的人拿不到后台令牌（S2） |

## 2. STR 门店

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `store` | code, name, timezone, address, contact_phone, business_hours(jsonb), business_day_cutoff(time，默认 06:00), quote_hold_minutes, version, layout_version(S10b), logo_mime, logo_data(bytea), logo_version, accent(S25，默认 indigo) | 营业时间按星期几设置，打烊早于或等于开门表示跨午夜；营业日由 `business_day()` 计算（[billing-rules.md](../domain/billing-rules.md) §2.2）；logo 由店长在后台上传（PNG/JPEG/WebP，≤300KB，校验文件头），`GET /str/store/logo?v=` 公开读取并长缓存 |
| `table_type` | store_id, code, name, sort, billing_mode(PER_SEAT/PER_TABLE，◐ 预留) | 唯一 (store_id, code)；桌型列表，供 D5 的"日类型 × 桌型"定价使用（S2）。`billing_mode` 是包间等按桌收费的配置项（2026-12-06 决定预留，规则在 D5；加字段时随 S5 迁移） |
| `store_table` | store_id, code(T001), name, short_name(简称，可空，如 T1；用作访客编号前缀，2026-12-06 加入), capacity, zone, table_type_id, **service_status(IN_SERVICE/MAINTENANCE)**, version | 唯一 (store_id, short_name) WHERE short_name 不为空；桌位只保存是否停用；"占用"由 SES 是否有未关闭的桌位会话推导，见 [state-machines.md](../domain/state-machines.md) §1 |
| `table_tag` | table_id, kind(QR/NFC), token_hash, status(ACTIVE/REVOKED), issued_at, revoked_at | 唯一 (token_hash)；唯一 (table_id, kind) WHERE ACTIVE；只存哈希，明文只在发放时返回一次 |
| `shelf_zone` | store_id, code(R001 / R001-L02), parent_id, name | 层级：货架 → 层 |
| `layout_floor` | store_id, code(1F / 2F，≤8 位大写字母数字和 -), name(≤16，可空), sort | 地图楼层（S14b）：唯一 (store_id, code)；每店 1~5 层；和元素一起整张替换保存 |
| `layout_element` | store_id, floor(楼层编号，默认 1F), kind(TABLE/SHELF/WALL/DOOR/LABEL/ROOM/STAIRS/PLANT/DESK/WINDOW), ref_id(桌位或货架 ID，TABLE/SHELF 必填，其他必须为空), label(≤16；ROOM 必填), x, y, w, h（整数格）, shape(只有桌位：RECT/ROUND), rotation(0~345，15 的倍数) | 二维地图（S10b；S14b 分楼层）：每层画布 40 × 24 格，元素必须在画布内（按未旋转的矩形算）；部分唯一 (store_id, ref_id) WHERE ref_id 不为空（同一张桌整张图只摆一次）；整张图替换保存，`store.layout_version` 校验并发 |

## 3. SES 营业会话

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `table_session` | store_id, table_id, status(OPEN/RELEASED), locked_at, locked_by(staff_id), released_at, release_reason(ALL_CLOSED/MOVED_OUT), version | **唯一 (table_id) WHERE status=OPEN** |
| `session_link` | table_session_id, kind(RESERVATION/PARTY), ref_id | 锁桌时关联的预约或拼团（取代"签到"） |
| `seat` | store_id, table_session_id, seq_no(本会话内的登记顺序), business_day, label(访客编号，如 T2-03), note(店员备注，可空), status(ACTIVE/QUOTED/CLOSED/CLOSED_WITH_DEBT/WRITTEN_OFF/REMOVED), started_at, added_by(staff_id), user_id(绑定的用户，可空), bound_at, bound_by(STAFF/USER), billing_end_at, closed_at, close_type(PAID/DEBT/WRITTEN_OFF/REMOVED), version | **唯一 (user_id) WHERE status IN (ACTIVE, QUOTED)**；唯一 (table_session_id, seq_no)；唯一 (store_id, business_day, label)（R35）；状态见 state-machines §2 |
| `checkout` | store_id, initiated_by(staff_id), status(OPEN/CANCELLED/COMPLETED), order_id(当前订单，重新报价后换成新订单), requested_at, completed_at, cancelled_at, version | 一次结账，只由店员发起，可包含**全店任意**计费中的玩家（可跨桌，core-flow R12、R15） |
| `checkout_seat` | checkout_id, seat_id, end_override_at(店员填的实际离开时间), end_reason, active | **唯一 (seat_id) WHERE active**（R32）；取消或完成时 active=false。玩家的计费截止时间记在 `seat.billing_end_at` |
| `seat_event` | seat_id, table_session_id, type, actor, payload(jsonb), occurred_at | 只追加；玩家时间线（登记、绑定、解除绑定、移动、开始时间修正等） |

说明：
- 实现进度：S4 建 `table_session`、`seat`、`seat_event`；S5a 加 `checkout`、`checkout_seat` 和 QUOTED / CLOSED / CLOSED_WITH_DEBT / WRITTEN_OFF 状态（迁移 0008）；`session_link` 在 S7 加入。
- 计费分段不单独存表：结账时由 `seat_event` 的 ADDED（初始桌）和每次 MOVED_IN（换桌时刻、新桌）推出，交给 TXN 计算（S5a）。
- **签到已取消。** 到店历史由已绑定的玩家推导；预约和拼团的到店，以锁桌时的 `session_link` 为准。
- **没有"付款人"字段**（2026-12-06，core-flow v2）：结账一律由店员操作，谁付哪些玩家在结账时决定，记录在 `checkout` 和订单上；每个玩家在订单里单独一行（R33）。
- 欠款归属玩家绑定的用户（R17）；未绑定玩家的坏账记在订单上（R34），不归属任何用户。

## 4. GAM 桌游资产

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `game_title` | code(G0001 / G0001-E01), **kind(BASE/EXPANSION), base_title_id**, name, aliases[], difficulty(1~5 整数), min/max_players, **best_players[]（最佳人数）, skip_players[]（区间里不支持的人数）**（迁移 0074）, duration_min, cover_url, rules_summary, tutorial_links(jsonb), listed(是否在顾客端显示), **arrival_status(ARRIVED/CROWDFUNDING/IN_TRANSIT), ship_on, ship_precision(MONTH/DAY), arrived_on**（S16，迁移 0043）, version | 作品；即将到店（众筹中、在路上）的不进顾客作品列表，只在「即将到店」；**扩展也是作品**，挂在基础作品下（扩展不能再挂扩展）（S3 Q1）；详情页区块的数据来源（见 ui/information-architecture §4） |
| `vocabulary_term` / `title_term` | kind(MECHANIC/STAFF_TAG), name, sort, active / title_id, term_id | 机制和店员推荐标签只能从词表选（S3 Q4）；唯一 (kind, name) |
| `mechanic_alias` | store_id, source(GSTONE), alias, term_id(FK vocabulary_term) | S28d（GAM-17，迁移 0061）：集石机制名称 → 本店机制。唯一 (store_id, source, alias)；机制停用时不参与匹配 |
| `game_edition` | title_id, code(G0001-V01 / G0001-E01-V01), name, language, publisher, version | 版本（S3 去掉 is_expansion，扩展改由作品表达） |
| `edition_relation` | from_edition_id, to_edition_id, kind(REQUIRES/COMPATIBLE_WITH/LANGUAGE_VARIANT_OF) | 版本之间的关系，不靠编号前缀推断；不允许成环。扩展属于哪个基础作品由 `game_title.base_title_id` 表达（S3） |
| `asset` | store_id, code, asset_type(GAME_COPY/DEVICE) | 资产统称 |
| `game_copy` | asset_id(PK), edition_id, **status**(ON_SHELF/ON_TABLE/TO_RESHELVE/INSPECTION/MAINTENANCE/RETIRED/RENTED), home_shelf_zone_id, note, version, purchase_price_fen, purchased_on, purchase_channel（值在数据字典 `gam.purchase_channel`，S28c） | 状态见 state-machines §4；在桌、待归位只能经登记、释放产生（S6）；采购信息（S17）为空表示未知，只对有 `gam.catalog.manage` 的人可见 |
| `import_batch` | store_id, file_name, file_sha256, row_count, created_titles, created_editions, created_copies, actor_id, created_at | 批量导入批次记录（S3） |
| `tag_credential` | asset_id, kind(NFC/UHF/QR), value, status(ACTIVE/REVOKED), bound_at, revoked_at | value：NFC/QR 存令牌的 SHA-256，UHF 存规范化 EPC；唯一 (kind, value) WHERE ACTIVE、唯一 (asset_id, kind) WHERE ACTIVE；保留历史（S3） |
| `table_placement` | store_id, copy_id, table_session_id, table_id, placed_at, placed_by_type(USER/STAFF/RFID), placed_by_id, ended_at, end_reason(MOVED/RESHELVED/TABLE_RELEASED/CORRECTED/MAINTENANCE) | **唯一 (copy_id) WHERE ended_at IS NULL**；索引 (table_session_id) WHERE ended_at IS NULL；桌、会话只存 ID（S6） |
| `asset_location_history` | asset_id, location_type(SHELF/TABLE/RENTED), location_id, from_at, to_at | 位置历史；唯一 (asset_id) WHERE to_at IS NULL。在桌写 TABLE，归位写归属货架层，送修 / 送检从桌上拿走时只结束当前记录（S6） |
| `component_manifest` | copy_id(PK), items(jsonb `[{name, qty}]`，最多 100 项), version, updated_at | 配件清单（S6） |
| `maintenance_record` | id, copy_id, kind（值在数据字典 `gam.maintenance_kind`，S28c）, description, cost_fen, opened_at, opened_by, closed_at, closed_by | 只追加和编辑，不删除；送修自动开、离开维修自动结束（S6） |
| `wishlist` | store_id, user_id, title_id, created_at, available_notified, notified_at | 想玩清单（S10b，GAM-12）。唯一 (store_id, user_id, title_id)；每人上限和提醒间隔见 `gam.settings`（S28d，默认 50 款、24 小时）；`available_notified` 表示这一轮"有货"已经提醒过（或加入时就有货），没货时清除。注销时删除 |
| `game_match` / `match_participant` | table_session_id, title_id, started_at, ended_at / user_id, result(jsonb) | 顾客自填，仅作参考 |
| `rental` | store_id, copy_id(FK game_copy), user_id, **status**(PENDING/ACTIVE/OVERDUE/RETURNED/CANCELLED/LOST), days, note, deposit_fen, deposit_order_id, rented_at, started_at, due_at, reminded_at, returned_at, condition(OK/MISSING/DAMAGED), condition_note, rent_fen, overdue_fen, damage_fen, fee_order_id, cancel_reason, created_by, returned_by, status_at, version | S12b。部分唯一 (copy_id) WHERE 未结束；索引 (user_id, status)、(store_id, status, due_at)。押金不另建账本：押金订单（TXN，来源 RENTAL_DEPOSIT）就是记录 |
| `title_rating` | store_id, title_id(FK game_title), user_id(IAM，不建外键), stars(1~5), updated_at | 顾客评分（S16，GAM-15，迁移 0043）。唯一 (store_id, title_id, user_id)，改分覆盖；玩过才能打；人数达到 `gam.settings` 的下限（默认 3）才显示平均分；注销时删除；只作参考，不进经营指标 |
| `game_match` | store_id, title_id(FK game_title), business_day, players(1~20), duration_minutes, note, created_by(可空：记录人注销且还有其他参与者), table_session_id(SES，可空，不建外键), score_sheet_id(RUL 计分表，可空，不建外键), score_detail(jsonb：各列颜色、各项得分、总分，不含是谁), deleted_at, created_at | S13c（迁移 0037），S35 加最后两个得分字段（迁移 0076）。顾客自愿填写，仅作参考，不进经营指标；记录人删除为软删除 |
| `match_participant` | match_id(FK), user_id, result(WIN/LOSE/DRAW/NONE), score, is_recorder, score_column(S35：得分明细里的第几列，可空) | S13c。主键 (match_id, user_id)；索引 (user_id)；注销时删除 |
| `match_photo` | match_id(PK，FK game_match，级联删除), data(JPEG，已去掉附加信息), created_at | S35 §4.5。每局最多一张，只有记录人能看；删除对局、注销时一起删 |
| `inspection_task` | store_id, copy_id(FK game_copy), reason(USAGE/AGE/MANUAL), status(OPEN/DONE/CANCELLED), uses_at_create, created_at, created_by, closed_at, closed_by, result(OK/MISSING/DAMAGED), missing(jsonb 配件名), note | S13c。部分唯一 (copy_id) WHERE status='OPEN'；索引 (copy_id, closed_at)。配置 `gam.inspection` |

## 5. TXN 计费与交易

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `pricing_version` | store_id, version_no, name, config(jsonb), status(DRAFT/PUBLISHED/RETIRED), effective_from, effective_to, published_by, created_at, version | 唯一 (store_id, version_no)；config 结构见 `app/txn/pricing.py` 的 `PricingConfig`（起步、取整、加班、日类型 × 桌型单价与封顶，billing-rules §2.1）；已发布版本的生效区间不重叠（发布和停用都加门店级咨询锁，并重算各版本的截止时间，S40） |
| `holiday` | store_id, day, day_type(WORKDAY/HOLIDAY), note | 唯一 (store_id, day)；覆盖“周六日为 HOLIDAY”的默认规则；按整年替换 |
| `product_category` | store_id, name, sort, pay_timing(AT_CHECKOUT/IMMEDIATE), wallet_allowed, member_discount_allowed, wallet_discount_allowed, active, version | 点单规则按分类配置（S5c） |
| `product` | store_id, category_id(FK), code, name, price_fen(>0), status(ON_SALE/OFF_SALE), sort, description, version | 唯一 (store_id, code)；改价只影响之后的点单 |
| `promotion` | store_id, kind(TIME_DISCOUNT/PACKAGE/NEW_CUSTOMER), name, stackable, active, config(jsonb：条件与优惠，见 `app/txn/promotions.py`), valid_from, valid_to(营业日), version, created_at/by, updated_at/by | 自动优惠（S10a）；只能停用不能删；修改时 version + 1，订单行快照记 ID 和版本。储值支付折扣仍在 MBR 设置里 |
| `coupon_template` | store_id, kind(AMOUNT_OFF/PERCENT_OFF/HOURS), name, config(jsonb), valid_days(1~365), stackable, active, version | 券模板（S10a） |
| `coupon` | store_id, template_id(FK), template_version, kind, name, config(快照), stackable, user_id, status(AVAILABLE/LOCKED/USED/REVOKED), issued_at, expires_at, order_id, used_at, issued_by, reason, source_code, source_params(JSONB，系统发券的来源说明码 + 参数：POINTS_REDEEM、AUTOMATION，手工发券和旧券为空，S22 迁移 0051), version | 一张券只能用一次：报价时锁定（行锁 + 状态条件），订单作废时释放，付清时 USED；CHECK LOCKED ⇔ 有 order_id；过期按 expires_at 判断不改状态；索引 (user_id, status)、(order_id) |
| `first_time_order` | store_id, user_id, order_id, paid_at | 唯一 (store_id, user_id)：用户第一张付清的时长费订单，判断新客首单（S10a） |
| `voucher_type` | store_id, platform, name, kind(FIXED_AMOUNT/HOURS), face_fen, hours, settle_price_fen(≥0), active, version | CHECK：FIXED_AMOUNT 必须有 face_fen，HOURS 必须有 hours（S5c） |
| `voucher_redemption` | store_id, voucher_type_id, platform, code(规范化大写), order_id, payment_id(唯一), seat_id, amount_fen, settle_price_fen(快照), status(REDEEMED/REVERSED), created_at, created_by, reversed_at | **唯一 (store_id, platform, code) WHERE status='REDEEMED'**：同一券码只能核销一次，撤销后可再用 |
| `pending_charge` | store_id, seat_id, user_id(点单顾客，可空), product_id, name, unit_price_fen, qty(1~999，实际上限见 `txn.settings`), rules(jsonb，分类规则快照), status(PENDING/BILLED/CANCELLED), order_id, created_at, created_by, cancelled_at, cancelled_by, cancel_reason | 挂到结账的点单；报价时 BILLED 并写入 order_id，订单作废回 PENDING；索引 (seat_id, status)。只存 seat_id，TXN 不读 SES 的表 |
| `sales_order` | store_id, code(O20261206-0001，按营业日流水), pay_code(订单码随机串), business_day, bill_to_user_id, source_type(CHECKOUT/SEAT_DEBT/WRITE_OFF/MEMBERSHIP/TOPUP/PRODUCT/RSV_DEPOSIT（预约押金，S7a）/RENTAL_DEPOSIT（租借押金）/RENTAL_FEE（租借费用，S12b）), source_id, **status**(QUOTED/OUTSTANDING/PAID/VOIDED/WRITTEN_OFF), subtotal_fen, adjust_fen(负数行合计：会员优惠、储值折扣、改价，≤0), total_fen, paid_fen, pricing_version_ids(jsonb), quote_expires_at, overpaid, created_at, created_by, voided_at, paid_at, refunded_fen(CHECK 0 ≤ refunded_fen ≤ paid_fen，S5c), overpaid_refunded_fen(其中退多收的合计，CHECK ≤ refunded_fen，S51), forfeited_at(押金没收时刻，S7a), version | 状态见 state-machines §6。结账：**一张结账单一张订单，每个玩家一行**（R33）；`bill_to_user_id` 是付款的用户（店员结账、线下收款时可为空）；代结账转欠款时按玩家绑定的用户拆成各自的欠款订单 |
| `order_line` | order_id, seq, kind(正数行 SEAT_TIME/MEMBERSHIP/TOPUP；PRODUCT；DEPOSIT（S7a）；RENTAL（租金、逾期费、赔偿，S12b）；负数行 ADJUSTMENT/REDEMPTION/WALLET_DISCOUNT/MEMBER_DISCOUNT/PROMOTION（S10a）；COUPON（券行负数，换券时追加正数冲回行，快照 reversal_of，S10a）), ref_type, ref_id(如 seat_id), description(后端生成的中文句，保留), desc_code / desc_params(说明模板码 + 参数，迁移 0050，前端按码翻译；旧行为空，参数不含个人资料，金额为整数分，名称类是业务数据原样放入), minutes, amount_fen, snapshot(jsonb：价格版本、分段、计费分钟、加班、封顶), reason(改价原因), created_at, created_by | 创建后不改；统计时按 SEAT_TIME 行拆到玩家 |
| `payment` | store_id, order_id, channel(WECHAT/CASH/OTHER_OFFLINE/WALLET/VOUCHER), amount_fen, status(INITIATED/CONFIRMED/FAILED/CLOSED), provider_txn_id, prepay(jsonb，给客户端的支付参数), payer_user_id, recorded_by(staff_id), created_at, expires_at, confirmed_at, closed_at, version | 唯一 (channel, provider_txn_id)；**唯一 (order_id) WHERE status=INITIATED**（一张订单同时只有一笔进行中的线上支付）；金额不可改 |
| `payment_allocation` | payment_id, order_id, amount_fen | 一笔支付分摊到多张订单 |
| `refund` | store_id, order_id, payment_id, channel(实际退回的渠道；储值付款人已注销时是线下渠道，和支付的不同，S42), amount_fen(>0), overpaid_fen(其中退多收的部分，CHECK 0~amount_fen，S51), status(PENDING/SUCCEEDED/FAILED), line_ids(jsonb), reason, provider_refund_id, created_at, created_by, completed_at, checked_at | 只追加；`checked_at` 是处理中时上次向平台查询的时间（S28e，迁移 0063）；按支付逐笔退，同一笔支付累计退款 ≤ 支付金额（S5c） |
| `reconciliation_batch` | store_id, channel(WECHAT/VOUCHER/CASH/OTHER_OFFLINE), platform(VOUCHER 必填), business_day, source(IMPORT/COUNT), status(BALANCED/HAS_DIFF/RESOLVED), internal_fen, external_fen, matched_count, diff_count, created_at, created_by | 一次对账（S5d）；同渠道同日可多次，以最新为准；CHECK 只有 VOUCHER 带 platform |
| `reconciliation_item` | batch_id(FK), seq, kind(PAY/REFUND/VOUCHER/TOTAL), result(MATCHED/AMOUNT_MISMATCH/ONLY_EXTERNAL/ONLY_INTERNAL), ref_id(支付 / 退款 / 核销), order_id, external_ref, internal_fen, external_fen, resolved_at, resolved_by, resolution_note | 比对结果；处理差异只填说明，不改订单或资金 |

收入日报不落表：按订单、支付、退款和储值流水实时计算（`txn/service/reports.py`，口径见 metrics §3 与 S5d spec §4.2）。

**欠款**不单独建表：代结账产生的订单状态为 `OUTSTANDING`，补缴就是支付这张订单。"某用户是否有欠款"由 TXN 的 service 回答。

## 6. MBR 会员

S5b 实现（迁移 0010，schema `mbr`）。权益配置结构见 `app/mbr/benefits.py` 的 `BenefitConfig`（billing-rules §3）。

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `membership_product` | store_id, code, name, price_fen, status(ON_SALE/OFF_SALE), sort, description, current_version_no, version | 唯一 (store_id, code)；price_fen ≥ 0 |
| `benefit_version` | product_id, version_no, config(jsonb), created_by, created_at | 唯一 (product_id, version_no)；只追加；新版本只影响之后售出的卡 |
| `membership` | store_id, user_id, product_id, benefit_version_id, valid_from_day, valid_to_day(date), status(ACTIVE/SUSPENDED/REFUNDED), source_order_id, suspended_reason, version | 唯一 (source_order_id)；CHECK from ≤ to；索引 (user_id, valid_to_day)；“已到期”由日期推导，不存状态 |
| `entitlement_redemption` | membership_id, order_id, seat_id, business_day, amount_fen, created_at | 唯一 (membership_id, order_id, seat_id)；只追加（撤销在 S5c 退款时加 reversed_by） |
| `wallet_account` | store_id, user_id, principal_fen ≥ 0, bonus_fen ≥ 0, version | 唯一 (store_id, user_id)；余额是账本的缓存，扣款时 FOR UPDATE |
| `wallet_ledger` | account_id, type(TOPUP/BONUS/SPEND/REFUND/REVERSAL), bucket(PRINCIPAL/BONUS), amount_fen(带符号，≠0), balance_after_fen ≥ 0, ref_type, ref_id, idempotency_key, reason, created_by, created_at | 只追加；唯一 (idempotency_key, bucket)；键：`topup:<订单>`、`pay:<支付>`、`adjust:<uuid>` |
| `student_verification` | store_id, user_id, valid_to(date), verified_by, created_at, revoked_at, revoked_by, revoke_reason | 索引 (user_id, created_at)；有效 = 最新一条未撤销且未过期 |

| `customer_profile` | user_id（主键）, store_id, stage, stage_since, first_visit_day, last_visit_day, visit_days, spend_fen, r, f, m, segment, is_member, refreshed_at | S13b（迁移 0036）。整店刷新的快照；索引 (store_id, stage)；注销时删除 |
| `segment_refresh` | store_id（主键）, business_day, refreshed_at, users, triggered | S13b。没有记录 = 还没建基线；刷新时 FOR UPDATE 串行 |
| `automation_rule` | store_id, name, stage, member_filter, min_m, coupon_template_id（TXN，跨模块不建外键）, message, cooldown_days, active, created_at, version | S13b。CHECK 发券和消息至少一个；只停用不删除 |
| `automation_run` | store_id, rule_id(FK), user_id, stage, run_day, status(DONE/SKIPPED), coupon_id, notified, reason, reason_code, created_at | S13b；`reason_code` 是跳过原因的错误码（S22 追加，旧记录为空）。唯一 (rule_id, user_id, run_day)；注销时删除 |

| `points_lot` | store_id, user_id, amount, remaining ≥ 0, expires_at（可空 = 永不过期）, source_key, created_at | S18（迁移 0046）。每笔获得一条；唯一 (source_key)；先用最早过期的；remaining 只在用户咨询锁内改 |
| `points_ledger` | store_id, user_id, delta(≠0), balance_after ≥ 0, kind(EARN_SPEND/EARN_VISIT/EARN_RATING/EARN_REFERRAL/REDEEM/REDEEM_RETURN/REVERSE/EXPIRE/ADJUST), source_key, ref_type, ref_id, note, created_by, created_at | S18。只追加；唯一 (source_key)；余额 = 各批 remaining 之和 = 明细之和；并发靠 `pg_advisory_xact_lock(mbr.points:<user>)` |
| `points_referral` | user_id（主键）, referrer_id, created_at, rewarded_at | S18。被邀请人 → 邀请人；每个被邀请人只奖励一次 |
| `points_reward` | store_id, name, cost, kind(COUPON/PRODUCT), coupon_template_id / product_id（TXN，跨模块不建外键）, stock（空 = 不限）, per_user_limit, active, sort, version | S18。兑换项；只停用不删除 |
| `points_redemption` | store_id, reward_id(FK), user_id, name, kind, cost, code（6 位，商品类）, status(ISSUED/PENDING/USED/CANCELLED/EXPIRED), coupon_id, expires_at, used_by, created_at, closed_at | S18。兑换单；取消、过期退回积分（键 `RETURN:<兑换单>`） |
| `user_badge` | user_id, badge_code, awarded_at, tier, tier_awarded_at | S18。唯一 (user_id, badge_code)；获得后永久保留；tier 是已达到的级别（1~3，只升不降，迁移 0047）；注销时删除 |

配置（`plt.config_version`）：`mbr.wallet`（档位、自定义金额、储值支付折扣、扣款顺序）；`mbr.segments`（分群阈值，S13b）；`mbr.points`（积分获得、过期、兑换单保留天数，S18）；`mbr.badges`（徽章定义，含可选的素材名 `icon`、三级门槛 `threshold` / `threshold_2` / `threshold_3`，S18）；TXN 的 `txn.member_pricing`（会员价按谁算）。

## 7. RSV 预约与组局

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `reservation` | store_id, user_id(可空：电话预定未关联顾客), start_at, end_at, party_size(≥1), wish_title_ids(jsonb，作品 ID，≤5), held_table_id(只有店员能指定), note(≤64 字，不写个人资料), status(PENDING/CONFIRMED/CANCELLED/ARRIVED/NO_SHOW), deposit_fen(≥0，创建时的押金快照), deposit_order_id, cancel_reason, cancelled_by(USER/STAFF/SYSTEM), arrived_table_session_id, status_at, created_by(店员代建时的员工), created_at, version | S7a 实现（迁移 0017）。状态见 state-machines §7。CHECK end_at > start_at；索引 (store_id, start_at)、(user_id, status)、(held_table_id, start_at) WHERE 有效。**同桌有效预约时段不重叠**由服务层在桌位咨询锁内检查（不用排除约束，便于以后放宽）；每人有效条数同样在用户咨询锁内检查 |
| `party` | store_id, organizer_user_id, title_id(可空=开放式), start_at, end_at, min_size, max_size, experience(ANY/PLAYED/EXPERT), beginner_friendly, intro(≤64 字，公开显示), deadline_at(开始前 `party_deadline_minutes`), status(OPEN/CONFIRMED/CANCELLED/COMPLETED), member_count(JOINED 成员数缓存), cancel_reason, cancelled_by(USER/STAFF/SYSTEM), arrived_table_session_id, status_at, created_at, version | S7b 实现（迁移 0018）。状态见 state-machines §8。CHECK 2 ≤ min_size ≤ max_size、0 ≤ member_count ≤ max_size、end_at > start_at；索引 (store_id, start_at)、(organizer_user_id, status)。"已满"不是状态，由 member_count = max_size 推导 |
| `party_member` | party_id(FK), user_id, status(JOINED/LEFT), joined_at, left_at | 部分唯一 (party_id, user_id) WHERE JOINED；退出只改状态，再加入是新的一行；加入、退出在拼团行锁内维护 member_count |
| `waitlist_ticket` | — | ⏸ MVP 之后 |

配置（`plt.config_version`）：`rsv.settings`（提前天数、时长、人数、每人条数、预留窗口、爽约时限、押金与退还时限，S7a spec §4.6；拼团人数上限、每人发起条数、截止提前量，S7b spec §4.8）。

## 8. OPS 运营

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `service_ticket` | store_id, type(CALL/CHECKOUT_HELP/ORDER/TEACH/RULES/CLEAN/RESHELVE/REPAIR/OTHER), status(OPEN/IN_PROGRESS/DONE/CANCELLED), source(USER/STAFF/EVENT), table_id, table_session_id, copy_id, note(≤100), requested_by_user_id, created_by_staff_id, assignee_staff_id, created_at, claimed_at, done_at, cancelled_at, cancel_reason, status_at, version；S8b 加 teach_title_id、teach_players（教学 / 规则讲解完成时可填） | S8a 已实现（schema `ops`，迁移 0019）。部分唯一：顾客呼叫同桌同类只有一条活跃 `(table_id, type) WHERE source='USER' AND status IN (OPEN, IN_PROGRESS)`；归位工单每盒一条 `(copy_id) WHERE type='RESHELVE' AND 活跃`。归位待办 = type RESHELVE 的工单 |
| `ticket_event` | ticket_id, type, actor, occurred_at | S8a 未建：工单流转靠 `TICKET_*` 事件（outbox）和审计（指派）追溯 |
| `checklist_template` | store_id, name(≤30), kind(OPEN/CLOSE/DAILY), items(jsonb `[{key,text}]`), active, sort, updated_at | S8b 已实现（迁移 0021）。条目 key 保留到下次编辑：改文字不换 key，新增条目生成新 key |
| `checklist_run` | store_id, template_id, business_day, name, kind, items(jsonb 快照), created_at | S8b。唯一 (template_id, business_day)；第一次勾选时创建并快照条目，当天改模板不影响已开始的执行 |
| `checklist_run_item` | run_id, item_key, done, note(≤100), staff_id, updated_at | S8b。唯一 (run_id, item_key)；可以取消勾选，记录最后一次操作人 |
| `shift_handover` | store_id, status(PENDING/ACKNOWLEDGED/CANCELLED), from_staff_id, to_staff_id, note(≤200), summary(jsonb：未完成工单、打开的异常、没勾的检查项快照), created_at, closed_at | S8b。部分唯一 (store_id) WHERE PENDING（全店同时一条待接班）。`shift` 未建：不排班、不打卡 |
| `exception_case` | store_id, type(DEBT/BAD_DEBT/OVERTIME_SEAT/PAYMENT_MISMATCH/PAID_ON_VOID/RENTAL_OVERDUE（S12b）/DEVICE_OFFLINE（I0，ref_type DEVICE）/REFUND_FAILED（S28e，ref_type REFUND）), status(OPEN/RESOLVED/DISMISSED), ref_type, ref_id, table_id, amount_fen, detail(jsonb), opened_at, closed_at, close_reason, closed_by_staff_id | S8a 已实现。唯一 (type, ref_type, ref_id) WHERE OPEN；RESOLVED = 事件自动关闭，DISMISSED = 手工关闭（必填原因、审计） |
| `unmet_demand` | store_id, kind(TABLE_FULL/GAME_UNAVAILABLE/OTHER), source(STAFF/USER), business_day, party_size, title_id, note(≤100), staff_id, user_id, created_at | S8b。部分唯一 (user_id, title_id, business_day) WHERE source='USER'（顾客"想玩"同人同作品同营业日一条）；user_id 只用于去重，不对外显示 |
| `churn_record` | store_id, business_day, reason（取自 `ops.settings.churn_reasons`）, note(≤100), staff_id, created_at | S8b。不关联顾客；店员 10 分钟内可删自己的 |
| `staff_work_log` | — | S8b 未建：工作记录由工单、勾选、交接班实时汇总（`/ops/work`），没有手工工时 |

## 9. PLT 平台

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `outbox` | id(=event_id), event_type, schema_version, store_id, entity_key, occurred_at, payload(jsonb), envelope(jsonb), status(PENDING/PUBLISHED/FAILED), attempts, next_attempt_at, last_error, published_at | 业务事务内写入；同一 entity_key 按 occurred_at 顺序投递 |
| `consumed_event` | consumer, event_id, consumed_at | 主键 (consumer, event_id)，保证订阅者幂等 |
| `idempotency_record` | scope, key, request_hash, response(jsonb), created_at, cleaned_at | 唯一 (scope, key)；接口幂等键。满 24 小时清掉响应里的顾客资料并写 `cleaned_at`（S49 迁移 0078） |
| `audit_log` | store_id, actor_type, actor_id, action, target_type, target_id, reason, before/after(jsonb), occurred_at | 只追加；不含个人资料原文 |
| `notification` | store_id, recipient_type(STAFF_ALL/STAFF/USER), recipient_id, channel(IN_APP/GROUP_BOT/SUBSCRIBE_MSG), template, title(≤100), payload(jsonb，不含个人资料), status, created_at | S8a 已实现（迁移 0020）。店员站内通知只看最近 7 天；平板实时靠 SSE 信号，不落表 |
| `notification_cursor` | staff_id(PK), read_at | S8a：店员"已读到"的时间点，早于它的站内通知算已读（代替逐条已读表） |
| `config_version` | store_id, key, version_no, value(jsonb), effective_from, status | 规则配置中心；唯一 (store_id, key, version_no)，store_id 为空表示全店通用 |
| `sys_dict_type` | **code**, name, module, extendable, color_mode(EDITABLE/LOCKED/NONE), sort | S28c 迁移 0060：字典类型，只能通过迁移新增；`extendable` 的三个类型店长可以加值 |
| `sys_dict_data` | **type_code, value**, label, label_en, label_ja, color, sort, active, is_system, required, version | S28c 迁移 0060：状态和类型的名称与颜色；同一类型里启用的中文名称唯一（部分唯一索引）。其他模块只通过 PLT 的 service 读 |
| `job_state` | name, last_started_at, last_finished_at, last_error | 定时任务的运行记录（S1 新增），配合 advisory lock 防止多进程重复执行 |

## 10. DAT 数据

| 表 | 关键字段 | 约束 / 说明 |
|---|---|---|
| `metric_definition` | code, version, name, category, unit, definition, sources[], effective_from | S9a 已实现（schema `dat`，迁移 0022）。唯一 (code, version)，只追加；当前版本 = 最大 version；内容来自 `app/dat/metrics.py` |
| `analytics_event` | id（客户端 UUID，主键去重）, store_id, event_name, occurred_at, received_at, business_day, clock_skewed, user_id, client_id, app, page_id, entry, props(jsonb), app_version | S9a。不存个人资料；原始记录保留 `dat.settings.analytics_retention_months`（13）个月，只删已汇总的营业日 |
| `analytics_daily` | store_id, business_day, app, event_name, page_id（空串 = 无页面）, events, clients, updated_at | S9a。唯一 (store_id, business_day, app, event_name, page_id) |
| `business_event` | — | S9a 未建：领域事件长期保存在 PLT outbox，不复制 |
| `daily_metric` | — | S9a 未建：店铺状况实时计算，变慢时再加预计算（不改接口） |
| `personal_report` | store_id, user_id, period（YYYY-MM 或 YYYY）, kind（MONTH / YEAR）, content（jsonb，统计快照 + 生成时可见的同伴 user_id 与次数）, generated_at | S9b。唯一 (user_id, period)；注销时删除；同伴展示时再按当前可见设置过滤 |
| `quality_issue` | store_id, kind（LONG_SEAT / OPEN_PAST_DAY / EVENT_FAILED / JOB_FAILING / TRACK_SKEW / BACKUP_STALE）, ref_type, ref_id, business_day, detail（jsonb，只放 ID 和数字）, status（OPEN / RESOLVED / IGNORED）, first_seen_at, last_seen_at, resolved_at, ignore_reason | S9c。唯一 (store_id, kind, ref_id)；定时扫描幂等，条件消失自动恢复 |
| `data_quality_issue` | — | 数据质量问题（S9b） |
| `campaign` | store_id, name, starts_on, ends_on, note, created_at, version | S13a（迁移 0035）。只停用不删除（没有删除接口） |
| `channel` | store_id, code, name, campaign_id（可空）, active, created_at, version | S13a。唯一 (store_id, code)，编号建后不能改 |
| `acquisition` | user_id（主键）, store_id, channel_id（可空 = 没有来源）, attributed_at | S13a。每个新用户一条（订阅 USER_REGISTERED），注销时删除 |
| `weather_day` | store_id, day, kind（SUNNY/CLOUDY/RAIN/SNOW/OTHER）, temp_high, temp_low（整数 ℃，可空）, precipitation, source（MANUAL/IMPORT/ADAPTER）, updated_by, updated_at | S13d（迁移 0038）。唯一 (store_id, day)；适配器不覆盖手工和导入的记录。节假日不另存，读 TXN 的 `holiday` |
| `school_period` | store_id, name, kind（TERM/EXAM/VACATION）, start_day, end_day（含）, created_at, version | S13d。同类型不重叠、假期不与上课考试周重叠（服务层在门店咨询锁内检查）；允许删除 |

## 11. IOT（I0 模拟输入与影子模式，迁移 0039）

| 表 | 主要字段 | 说明 |
|---|---|---|
| `device` | store_id, code, name, active, key_hash（SHA-256，明文密钥只在新建 / 换密钥时返回一次）, last_heartbeat_at, last_seen_at, offline, created_at, version | 唯一 (store_id, code)、唯一 key_hash；`offline` 只用来去重离线事件 |
| `read_zone` | store_id, code, name, kind（TABLE/SHELF/OTHER）, table_id（TABLE 必填）, shelf_zone_id, created_at, version | 唯一 (store_id, code)；桌、货架只存 ID，校验走 STR 公开接口 |
| `antenna_port` | (device_id, port) 主键, zone_id | 整体替换；没配置的端口读数丢弃计数 |
| `ingest_batch` | (device_id, batch_id) 主键, received_at, result（jsonb 计数） | 上报幂等：重放返回第一次的结果 |
| `observation` | id（bigint）, store_id, device_id, port, zone_id, epc, rssi, read_at, received_at | 原始读数，保留 `retention_days`（默认 30）天由定时任务删除；不做聚合存储 |
| `tag_state` | (store_id, epc) 主键, copy_id, state（UNKNOWN/CANDIDATE/CONFIRMED/MISSING/UNCERTAIN）, state_since, candidate_zone_id, candidate_since, confirmed_zone_id, confirmed_at, last_seen_at, evidence（jsonb）, updated_at | 只为已登记为 UHF 凭证的 EPC 建；只是观测，不改业务状态 |
| `suggestion` | store_id, copy_id, epc, zone_id, table_id, table_session_id, status（OPEN/ACCEPTED/DISMISSED/EXPIRED）, evidence, created_at, closed_at, close_reason, closed_by, misread | 部分唯一 (copy_id) WHERE OPEN；登记走 GAM 在桌登记 |

未建：`device_config_version`（阈值放在版本化配置 `iot.settings`）、`location_estimate`（即 `tag_state`）、`device_health_event`（离线走 OPS 异常与事件）。

## 12. RUL 规则助手（S24a，迁移 0053）

| 表 | 主要字段 | 约束 / 说明 |
|---|---|---|
| `rule_kb` | store_id, edition_id, title_id, name, language, rulebook_version, version_no, status（DRAFT/PUBLISHED/RETIRED）, sources（jsonb，含授权说明）, embed_model, eval_result, published_at, revision、tested_revision（S24c：内容版本和测过的版本，不一致就要重新测试）, format（S29：CHUNK 检索后回答 / WHOLE 整本规则回答）, includes（S29，jsonb：包含的扩展 key、name、edition_id，店里没登记的 edition_id 为空）, roles（S31，jsonb：可选角色的 code、name、ext、trait、level） | 唯一 (store_id, edition_id, version_no)；部分唯一 (store_id, edition_id) WHERE PUBLISHED；发布后内容不改（讲解除外） |
| `rule_section` | kb_id, code, doc, page, title, text, covers, ext（S29：只属于哪个扩展，对应 includes 的 key）, origin（S31：来历 ORIGINAL 原文 / TRANSCRIBED 照图转写 / EDITED 改写，没标明不能发布） | 唯一 (kb_id, code)；covers 不为空表示成组步骤的合并版 |
| `rule_patch` | kb_id, code, kind, text, basis, source_level, status, sections, supersedes | 唯一 (kb_id, code)；PENDING 不用于回答；kind 见字典 `rul.patch_kind`，HOUSE（本店的约定）只用于新格式（S29） |
| `rule_chunk` | kb_id, ref_code, text, vec（real[]，512 维） | 检索时载入内存计算，不用 pgvector（ADR 0013） |
| `rule_question` | kb_id, position, text, kind（PITFALL/NORMAL）, refs(jsonb) | 常问问题，只存问题和答案所在编号；唯一 (kb_id, position) |
| `rule_synonym` | kb_id, aliases, term | 顾客叫法 → 规则术语 |
| `rule_source` | store_id, title_id, kind（字典 `rul.source_kind`）, level（A/B，由 kind 决定）, name, publisher, language, version, url, license（授权说明，必填）, basis（判断依据）, size、sha256（只登记链接时为空）, created_by, created_at | S27f 迁移 0065：店长确认过的规则来源；唯一 (store_id, title_id, url)；文件在 `AGT_FILE_DIR/<门店>/rules/<id>`；S24c 起可用来建规则库，店长上传的没有 url，按 sha256 去重 |
| `rule_page` | source_id, page, text, ocr（图片识别）, cut（识别结果被截断）, regions(jsonb：插图和表格的位置、识别草稿) | S24c 迁移 0066，`regions` 是 0068；主键 (source_id, page)；删除来源时一起删除 |
| `rule_build` | store_id, kind（BUILD/TEST/LESSON/QUIZ）, title_id, edition_id, source_ids(jsonb), exts(jsonb，S29：哪些资料属于哪个扩展), comparison(jsonb，S29：中英文规则书的差别), book（S29：选定的 ZH/OTHER）, kb_id, cost_micro, report(jsonb，只有数量), lesson_written（S31：起草讲解已写入的单元数，重试时不再写）, created_by, created_at, finished_at | S24c：一次建库或重新测试；S24b 加单独起草讲解，S31 加学完测试 |
| `rule_build_call` | build_id, key, ref_id（费用账本编号）, reserved_micro, reply, created_at | S24c：每次模型调用的结果，重试时直接用，不重复付费；主键 (build_id, key)；定期清理 |
| `rule_test` | kb_id, position, kind（PITFALL/NORMAL/NONE）, question, expect, refs, answers, model_grade, model_note, staff_grade, reviewed_at 等 | S24c：测试题、几次回答、模型初判和店长判定；唯一 (kb_id, position) |
| `rule_figure` | kb_id, position, source_id（截图用，不设外键）, doc, page, box(jsonb，千分比坐标), is_table, text（识别草稿）, status（空=待处理 / ADDED / DONE） | S24c 迁移 0068：要店长核对的图表，没处理完不能发布；唯一 (kb_id, position)；随规则库删除 |
| `rule_lesson_step` | kb_id, position, kind（GOAL/SETUP/TURN/ACTION/END/PITFALL/ROLE/DEMO）, stage（OPENING 开局前 / LATER 用到再看 / ROLE 角色）, trigger（只有 LATER 有）, when(jsonb：人数、扩展、角色条件), title, text, example, refs(jsonb), note, confirmed_at | S24b、S31：讲解单元；position 是唯一的显示顺序，唯一 (kb_id, position)；随规则库删除 |
| `rule_art` | id, store_id, edition_id, name, mime, data, updated_at | S31：讲解用的图片素材（抠出的图标、牌面、配件），按桌游版本存，唯一 (store_id, edition_id, name)；图片不进仓库 |
| `rule_lesson_stat` | step_id, business_day, seen, example, asked, staff | S31：每个单元每个营业日看过、看例子、中途提问、请店员的次数，不记是谁；主键 (step_id, business_day)；随单元删除 |
| `rule_lesson_test` | kb_id, position, question, expect, refs(jsonb), when(jsonb：人数和扩展), answer, grade（RIGHT/WRONG/MISS）, note | S31："学完会不会"的题和最近一次结果；唯一 (kb_id, position)；随规则库删除 |
| `score_sheet` | id, store_id, edition_id, version_no, status（DRAFT/PUBLISHED/REVIEW/DISABLED/RETIRED）, content(jsonb：计分项、平局、结束条件、试算题), basis(jsonb：引用的规则条目 → 内容指纹), created_at, published_at | S35 迁移 0076：计分表；唯一 (store_id, edition_id, version_no)，同一版本最多一份 PUBLISHED；规则库换版后引用的条目有改动就转 REVIEW |
| `qa_session` | store_id, edition_id, user_id, created_at | 注销、到期时删除 |
| `qa_message` | session_id, kb_id, user_id, table_id（店员为空）, business_day, idempotency_key, status（PENDING/DONE/FAILED）, question（已去掉手机号等）, result, conclusion, answer, details(jsonb), related(jsonb), cites(jsonb：编号、出处、引文), inferred, fallback, reused, helpful, feedback_reason, handled、handled_at（S24c：反馈的处理结果）, reserved_micro, cost_micro, duration_ms, review（S29：二次核对结果）, tokens_in、tokens_cached（S29：输入用量）, exts（S29：提问时桌上在用的扩展版本，不同时不复用回答）, unit_id（S31：提问时正在看的讲解单元，不设外键）, explain（S31，jsonb：回答附的讲解单元） | 唯一 (user_id, idempotency_key)；注销、到期时删除 |
| ~~`qa_daily_cost`~~ | — | S27a 迁移 0056 删除：旧数据迁入 `agt.agt_cost_ledger`（`ref_type=RUL_MIGRATED`）和 `agt_daily_cost` 的全店行 |

## 12a. AGT 门店助手（S27a 迁移 0055、0056；S27b 迁移 0057；S27d 迁移 0058）

| 表 | 主要字段 | 约束 / 说明 |
|---|---|---|
| `agt_turn` | store_id, subject_kind（VISITOR/SEATED/STAFF/MANAGER）, subject_key（哈希，不存用户编号）, business_day, idempotency_key, route（BASIC/RULE/AGENT/LIMIT）, status（RUNNING/DONE/STOPPED/FAILED）, stop_reason, steps, tokens_in/cached/out, cost_micro, result(jsonb，给界面的结果，不含提问), cards（S27b 本轮卡片数）, session_id（S27d 工作台会话，可空）, started_at, finished_at | 部分唯一 (store_id, subject_key) WHERE RUNNING（同一人同时一轮）；唯一 (store_id, subject_key, idempotency_key) |
| `agt_step` | turn_id, seq, kind（MODEL/TOOL）, tool, outcome（OK/DENIED/INVALID/ERROR）, reason_code, duration_ms, cost_micro | 唯一 (turn_id, seq)；不存参数和结果原文 |
| `agt_cost_ledger` | store_id, business_day, subject_kind, subject_key, entry（RESERVE/SETTLE）, amount_micro, ref_type（AGT/RUL/RUL_MIGRATED）, ref_id, turn_id, created_at | **只追加**（触发器）；唯一 (ref_type, ref_id, entry)：每次模型调用一条预留一条结算；按 turn_id 有索引（S30）；单位微元，不是资金流水 |
| `agt_daily_cost` | (store_id, business_day, subject_key) 主键, subject_kind, reserved_micro, settled_micro | 预留时锁行；`subject_key='*'` 是全店行（不含店长） |
| `agt_message` | store_id, user_id, question（已去掉手机号等，S30）, answer_text, chat_id（S30：页面生成的对话编号，可空）, route（S30）, edition_id（S30）, created_at | 本人对话，只给模型带上下文；保留期同 `rul.settings.retention_days`，注销删除 |
| `agt_card` | store_id, turn_id, subject_key（哈希）, action（CALL_STAFF/WISH/OPEN_RESERVE/OPEN_GAME/CLAIM_TICKET/RESHELVE）, params(jsonb，只有编号和枚举), display(jsonb，公开内容), status（PROPOSED/CONFIRMED/CANCELLED）, result（OK/原接口错误码）, expires_at, decided_at, reported_at | S27b 迁移 0057：待确认卡片；S27d 起有 session_id（工作台会话，可空），action 增加 CONFIG/PRICING_DRAFT/ASSIGN_TICKET/COMPLETE_TICKET/DISMISS_EXCEPTION；卡片编号就是原接口的幂等键；过期按时间判断，不改状态 |
| `agt_session` | store_id, owner_staff_id, title, created_at, last_used_at, archived_at, holder（窗口编号）, held_at | S27d 迁移 0058：店长工作台会话，只有创建者能看；`holder` 45 秒内续过的窗口可写，其他窗口只读；180 天（占位）未用的会话连同条目、文件删除 |
| `agt_entry` | session_id, turn_id, seq, kind（ASK/STEP/ANSWER/RESULT/CARD/LINK/JOB/NOTE）, data(jsonb，已去掉个人信息), created_at | 唯一 (session_id, seq)；工作台对话流，断线后按 seq 补发 |
| `agt_file` | store_id, session_id, owner_staff_id, name, mime, size, path, created_at, expires_at | 工作台上传的文件（图片、PDF、表格，单个 ≤ 50 MB 占位），文件本身在 `AGT_FILE_DIR` 卷里 |
| `agt_job` | store_id, session_id, owner_staff_id, kind（MONTH_SUMMARY）, status（QUEUED/RUNNING/DONE/FAILED/CANCELLED）, progress, step_text, params, result, error, attempts, created/started/heartbeat/finished/seen_at | 工作台后台任务；心跳 2 分钟不更新重新排队，3 次后标失败（RESTARTED） |

## 13. 关键约束汇总

| 约束 | 实现 |
|---|---|
| 一张桌最多一个未关闭的桌位会话 | `ses.table_session` 部分唯一索引 |
| 一个用户最多一个计费中的玩家 | `ses.seat` 部分唯一索引 |
| 一盒库存最多一条活跃的在桌记录；在桌与租出互斥 | `gam.table_placement` 部分唯一索引 + `game_copy.status` 乐观锁 |
| 支付回调不重复入账 | `txn.payment` 唯一 (channel, provider_txn_id) |
| 钱包不重复扣款 | `mbr.wallet_ledger` 唯一幂等键 + 账户行锁 |
| 订阅者不重复处理事件 | `plt.consumed_event` 主键 |
| 拼团不超员、不重复加入 | `rsv.party_member` 部分唯一索引 + 拼团行锁 |
