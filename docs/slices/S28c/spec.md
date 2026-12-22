# S28c 数据字典 — 规格（spec）

> 状态：**已冻结 v1**（用户 2026-12-22 确认范围；细节自审通过） · 更新：2026-12-22
> 需求 ID：PLT-12 · 依赖切片：S22、S25、S28b（共用 `pickText`） · 决定：[ADR 0016](../../architecture/adr/0016-data-dictionary.md)

## 1. 目标

- 状态、类型的名称和颜色只有一份，存数据库；两个前端、后端通知、助手工具都从这里取。
- 店长在后台能改名称（中英日）、颜色、排序，能新增团购平台、采购渠道、维护类型，不用发版。

系统变量仍在 `plt.config_version`，不动。

## 2. 非目标

- 不能新增、删除系统内置的键值，不能改状态流转、金额计算。
- 不进字典：按钮、页面说明、表单提示、错误提示、完整的通知句式、图标、助手的提示词和固定回复、桌游机制与推荐标签（已有 `gam.vocabulary_term`）、流失原因（已在 `ops.settings`）。
- 不按门店区分叫法。

## 3. 统一现有的不一致

迁移时采用下表"统一为"的名称，其余沿用现在的写法。

| 类型 | 键值 | 现有写法 | 统一为 | 依据 |
|---|---|---|---|---|
| 预约状态 | PENDING | 待付押金 / 待确认 | 待付押金 | 状态机；"待确认"是错的 |
| 库存状态 | MAINTENANCE | 维修中 / 维护中 | 维修中 | 术语表、其余页面 |
| 工单类型 | CALL、RULES、CLEAN | 呼叫店员、规则讲解、清理 / 叫店员、讲规则、清理桌面 | 呼叫店员、规则讲解、清理 | `packages/labels` |
| 异常类型 | PAYMENT_MISMATCH | 支付金额不符 / 金额不符 | 支付金额不符 | 同上 |
| 计费日类型 | HOLIDAY | 节假日 / 周末节假日 | 周末节假日 | billing-rules：周六、周日也算 |
| 积分来源 | EARN_REFERRAL、ADJUST | 邀请、调整 / 邀请好友、门店调整 | 邀请好友、门店调整 | 顾客端写法更清楚 |
| 储值流水 | BONUS | 赠送 / 充值赠送 | 充值赠送 | 同上 |
| 顾客身份 | VISITOR | 未入桌的顾客 / 未入桌顾客 | 未入桌顾客 | 后台写法 |

外部因素报表的日类型分"工作日 / 周末 / 节假日"三种，和计费日类型是两个类型，不合并。

## 4. 字典类型

"可扩展" = 店长能新增值。颜色：可改 / 锁定 / 无。

| 模块 | 类型编码 | 可扩展 | 颜色 |
|---|---|---|---|
| STR | `str.floor_status` 桌位状态 | 否 | **锁定**（S25：桌位状态色不变） |
| STR | `str.layout_kind` 地图元素 | 否 | 无 |
| TXN | `txn.order_status`、`txn.coupon_status`、`txn.refund_status`、`txn.pricing_status`、`txn.recon_status` | 否 | 可改 |
| TXN | `txn.order_source`、`txn.pay_channel`、`txn.coupon_kind`、`txn.promotion_kind`、`txn.voucher_kind`、`txn.pay_timing`、`txn.day_type`、`txn.recon_result`、`txn.recon_item_kind` | 否 | 无 |
| TXN | **`txn.voucher_platform` 团购平台** | **是** | 无 |
| MBR | `mbr.membership_state`、`mbr.redemption_status` | 否 | 可改 |
| MBR | `mbr.wallet_type`、`mbr.points_kind`、`mbr.stage`、`mbr.segment`、`mbr.member_filter`、`mbr.badge_kind` | 否 | 无 |
| RSV | `rsv.reservation_status`、`rsv.party_status` | 否 | 可改 |
| RSV | `rsv.experience` | 否 | 无 |
| OPS | `ops.ticket_status` | 否 | 可改 |
| OPS | `ops.ticket_type`、`ops.exception_type`、`ops.checklist_kind`、`ops.unmet_kind` | 否 | 无 |
| GAM | `gam.copy_status`、`gam.rental_status` | 否 | 可改 |
| GAM | `gam.arrival_status`、`gam.condition`、`gam.inspect_reason`、`gam.relation_kind`、`gam.placement_end_reason`、`gam.match_result`、`gam.tag_kind` | 否 | 无 |
| GAM | **`gam.purchase_channel` 采购渠道** | **是** | 无 |
| GAM | **`gam.maintenance_kind` 维护类型** | **是** | 无 |
| DAT | `dat.quality_status` | 否 | 可改 |
| DAT | `dat.quality_kind`、`dat.weather`、`dat.school_kind`、`dat.calendar_day_type`、`dat.weather_source`、`dat.forecast_basis`、`dat.metric_category`、`dat.play_slot` | 否 | 无 |
| IOT | `iot.tag_state`、`iot.suggestion_status` | 否 | 可改 |
| IOT | `iot.zone_kind` | 否 | 无 |
| AGT / RUL | `agt.card_status`、`agt.job_status` | 否 | 可改 |
| AGT / RUL | `agt.subject_kind`、`agt.report_kind`、`rul.level` | 否 | 无 |
| PLT | `plt.audit_module` 审计页的模块筛选 | 否 | 无 |

`plt.audit_module` 补上现在漏掉的设备（`iot.`）、规则助手（`rul.`）、门店助手（`agt.`）。

## 5. 规则

### 5.1 能改什么

| 字段 | 系统内置值 | 店长新增的值 |
|---|---|---|
| 键值 | 不可改 | 建立时填写，之后不可改；大写字母、数字、下划线，1~16 位 |
| 名称 | 可改，中文必填，最多 20 字；英日可空，最多 40 字 | 同左 |
| 颜色 | 按类型：可改 / 锁定 / 无 | 同左 |
| 排序 | 可改 | 可改 |
| 启用 | 不能停用；可扩展类型里除"必须保留"外可以停用 | 可以停用 |
| 删除 | 不能 | 不能，只能停用 |

- **必须保留**：`gam.maintenance_kind` 的 `REPAIR`（配件检查会自动生成）和 `OTHER`（团购平台没有这个值）。
- 停用的值不能再选，已有记录照常显示名称。
- 同一类型里，启用的值中文名称不能重复。
- 名称只按纯文本处理，不允许换行和控制字符。
- 颜色只能从 6 个语义色里选：灰 `gray`、主色 `brand`、绿 `green`、橙 `orange`、红 `red`、紫 `violet`。
- 每个系统内置值可以"恢复默认"。

### 5.2 可扩展类型的使用

- 新建团购券类型、导入团购对账、录入采购信息、登记维护时，后端校验值在字典里且启用；编辑旧记录时，保留原来的停用值不算错。
- 迁移时，数据库里已有但不在默认清单里的平台代码自动补成字典值，名称先用代码本身。

### 5.3 显示

- 按当前语言取名称；该语言为空时显示中文；字典里没有的值显示键值本身，不留空白。
- 取值顺序：接口最新结果 → 本机缓存 → 打包的内置默认值。字典接口失败不影响页面使用。
- 店长保存后，本人的页面立即更新；其他人下次打开或刷新时更新。
- 改名影响所有当前页面，包括历史记录的状态名。写入时就存成文字的内容（订单行名称、已发出的通知、已导出的文件）不变。

### 5.4 后端使用

店员通知、群机器人消息、助手工具返回、预测说明等用到的状态和类型名读字典（中文），删除各模块自己写的一份。解析用的别名（天气中文 → 键值）不是显示名，保留在代码里。

## 6. 数据、权限与审计

- 新表 `plt.sys_dict_type`、`plt.sys_dict_data`（PLT 所有）；其他模块通过 PLT 公开 service 读取。
- 读取：不需要登录（顾客登录前的页面也要用），只返回显示所需字段；内容不含个人资料。
- 修改：`plt.config.manage`。入口：M-06 规则配置 →「数据字典」。
- 审计：`plt.dict.create`、`plt.dict.update`，记改动前后。

## 7. 失败、并发与边界场景

| 场景 | 期望行为 |
|---|---|
| 两人同时改同一条 | 后保存的 409，不覆盖 |
| 后端新增了枚举值，忘了写字典迁移 | 测试失败，不能合并 |
| 接口返回了前端不认识的颜色 | 按灰色显示 |
| 已有自定义值时降级迁移 | 停止并说明原因，不改写用户数据 |

## 8. 验收用例

| ID | 场景 | 预期 |
|---|---|---|
| S28c-AC-01 | 对比后端枚举、CHECK 与字典 | 不可扩展类型的键值完全一致；可扩展类型包含全部内置值 |
| S28c-AC-02 | 店长把工单"呼叫店员"改成"叫店员" | 后台、小程序、新通知、助手卡片都显示新名称；旧通知不变；有审计 |
| S28c-AC-03 | 改订单状态的颜色 | 两端标签颜色一起变；桌位状态的颜色不能改 |
| S28c-AC-04 | 新增团购平台 `KUAISHOU`"快手" | 能建券类型、核销、导入对账；页面显示"快手" |
| S28c-AC-05 | 停用采购渠道"赠送" | 新录入不能选，接口也拒绝；旧记录仍显示"赠送"，改其他字段能保存 |
| S28c-AC-06 | 停用 `REPAIR` 或 `OTHER`；给系统类型新增值；改键值 | 都被拒绝，数据不变 |
| S28c-AC-07 | 英文、日文界面；清空某个英文名称 | 显示对应语言；清空的显示中文 |
| S28c-AC-08 | 字典接口失败（有缓存 / 没有缓存） | 分别用缓存、内置默认值；页面没有空白标签 |
| S28c-AC-09 | 名称含 `<script>`、换行、超长、同类型重名 | 换行、超长、重名被拒绝；`<script>` 按普通文字显示，不执行 |
| S28c-AC-10 | 未登录读取；没有 `plt.config.manage` 的员工修改 | 能读；修改 403 |
| S28c-AC-11 | 内容没变时再次读取 | 返回 304 |
| S28c-AC-12 | 扫描两端和后端源码 | §4 的类型不再有第二份名称或颜色映射（生成的默认值除外） |
| S28c-AC-13 | 第 3 节每一行 | 各页面显示"统一为"的名称 |
| S28c-AC-14 | 审计页按设备、规则助手、门店助手筛选 | 能选到，结果正确 |
| S28c-AC-15 | 两人同时改同一条；点"恢复默认" | 后者 409；恢复后与默认值文件一致 |

## 9. 待确认问题

无。占位取舍见 [open-questions](../../quality/open-questions.md) #171、#172。
