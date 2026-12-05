# S2 身份与门店资源 — 技术方案（plan）

> 状态：**已审核**（2026-12-05，用户确认） · 更新：2026-12-05
> 对应规格：[spec.md](spec.md)（已冻结）

## 1. 涉及模块

| 模块 | 改动内容 | 对外新增的接口 / 事件 |
|---|---|---|
| core | 鉴权改为可插拔：`Principal` 增加 `user_id`、`staff_id`、`permissions`；`get_principal` 调用启动时注册的令牌解析器（core 不导入 IAM）；新增 `require_permission(code, reason=False)` 依赖 | 供所有模块使用 |
| IAM（新） | 用户、微信身份、会话令牌、资料、身份码、凭证、员工、角色、权限点、邀请码、后台扫码登录、隐私设置、注销 | `iam.service`：`resolve_token`、`get_user_brief`（脱敏）、`identify_by_code`、`register_deletion_check`；事件 `USER_REGISTERED`、`USER_DELETED`、`STAFF_BOUND`、`STAFF_DISABLED` |
| STR（新） | 门店、营业时间、切日时刻、桌型、桌位、货架、桌位标签 | `str.service`：`get_store`、`business_day(at)`、`business_hours_on(day)`、`get_table`、`resolve_table_tag`；事件 `TABLE_SERVICE_CHANGED`、`TABLE_TAG_ISSUED` |
| PLT | 审计查询接口 | `GET /api/v1/plt/audit` |

依赖方向：IAM、STR 互不依赖（`staff.store_id` 只存 ID）。权限点清单放在 `app/core/permissions.py`（纯常量，供 IAM 初始化角色、各模块声明所需权限）。

## 2. 数据库

迁移：`2026xxxx_iam_init.py`、`2026xxxx_str_init.py`，各自建 schema `iam`、`str`。erd.md 同步更新。

**IAM**
| 表 | 要点 |
|---|---|
| `app_user` | 按 erd §1；`code` 由序列 `iam.user_code_seq` 生成 `U` + 6 位；`phone_enc` 用 AES-GCM 加密，`phone_masked` 单独存脱敏结果；`version` 乐观锁 |
| `wechat_identity` | 唯一 `(app_id, openid)`；注销时删除，所以同一微信再登录会建新号 |
| `auth_session`（新增） | `token_hash`(唯一)、`user_id`、`kind`(APP/ADMIN)、`expires_at`、`revoked_at`、`last_seen_at`；只存令牌的 SHA-256 |
| `identity_code`（新增） | `token_hash`(唯一)、`user_id`、`expires_at`；每分钟一个新码，过期记录由定时任务清理 |
| `user_credential` | 按 erd §1（S2 只建表，不发放实体凭证） |
| `staff` | 按 erd §1，加 `version`；唯一 `(store_id, user_id)` |
| `role` / `role_permission` | 按 erd §1；`role.version` 乐观锁；预设角色 `is_preset` 不能删除，`manager` 的权限点固定为全部 |
| `staff_invite`（新增） | `code_hash`(唯一)、`store_id`、`role_id`、`expires_at`、`used_by_user_id`、`used_at`、`created_by` |
| `admin_login_ticket`（新增） | `ticket_hash`(唯一)、`status`(PENDING/SCANNED/CONFIRMED/REJECTED/EXPIRED)、`user_id`、`expires_at`；确认后签发 ADMIN 会话，只能领取一次 |

**STR**
| 表 | 要点 |
|---|---|
| `store` | 按 erd §2，`business_day_cutoff`（time，默认 06:00）；`business_hours` jsonb：周一~周日各一项 `{open, close}` 或 `null`（不营业），`close <= open` 表示跨午夜 |
| `table_type`（新增） | `store_id`、`code`、`name`、`sort`；桌位引用它，价格（S5）按它定价 |
| `store_table` | 按 erd §2；唯一 `(store_id, code)`；只能停用不能删除 |
| `shelf_zone` | 按 erd §2；唯一 `(store_id, code)`；两级 |
| `table_tag` | 按 erd §2；`token` 只存哈希；部分唯一索引 `WHERE status='ACTIVE'`；同一张桌同一种类只能有一个 ACTIVE |

种子门店 ID = `store_id_for_code("S001")`，与 S1 的 `current_store_id()` 一致。

## 3. API

前缀 `/api/v1/iam`、`/api/v1/str`。写接口全部带 `Idempotency-Key`。

| 方法 | 路径 | 调用方 | 权限 | 说明 |
|---|---|---|---|---|
| POST | `/iam/auth/wechat-login` | 小程序 | 公开 | `{code}` → 令牌、用户、是否员工、权限点。微信换 openid 走后端适配器 |
| POST | `/iam/auth/logout` | 两端 | 本人 | 撤销当前会话 |
| GET / PATCH | `/iam/me` | 小程序 | 本人 | 资料、隐私设置 |
| POST | `/iam/me/phone` | 小程序 | 本人 | `{code}` 授权手机号（适配器换取） |
| POST | `/iam/me/identity-code` | 小程序 | 本人 | 签发新的动态码（有效 60 秒） |
| POST | `/iam/me/deletion` | 小程序 | 本人 | 注销：先跑所有已注册的检查，任何一项不通过返回 409 和原因列表 |
| POST | `/iam/identity-codes/resolve` | 店员 | 任一员工 | 动态码 → 用户简要信息（脱敏） |
| POST | `/iam/admin-login/tickets` | 后台 | 公开 | 生成登录二维码，有效 2 分钟 |
| GET | `/iam/admin-login/tickets/{id}` | 后台 | 公开（凭票据密钥） | 轮询状态；确认后一次性领取 ADMIN 令牌 |
| POST | `/iam/admin-login/tickets/scan`、`/confirm`、`/reject` | 小程序 | 在职员工 | 扫码只标记已扫描并打开确认页；确认、拒绝需手动点击 |
| GET / POST / PATCH | `/iam/staff`、`/iam/roles`、`/iam/permissions` | 后台 | `iam.staff.manage` | 员工列表、按用户编号添加、改角色、停用；角色增改、权限点 |
| POST | `/iam/staff-invites` | 后台 | `iam.staff.manage` | 生成邀请码（指定角色，有效期默认 24 小时） |
| POST | `/iam/staff-invites/accept` | 小程序 | 已登录用户 | 绑定为员工 |
| GET | `/iam/users/{code}` | 两端 | `iam.user.view` | 顾客简要资料（手机号脱敏） |
| GET / PUT | `/str/store` | 两端 / 后台 | 公开读 / `str.layout.manage` | 门店信息、营业时间、切日时刻 |
| CRUD | `/str/table-types`、`/str/tables`、`/str/shelves` | 后台 | `str.layout.manage` | 不提供删除，桌位只能停用 |
| POST | `/str/tables/{id}/service` | 两端 | `str.table.maintain`（需原因） | 停用 / 恢复 |
| POST | `/str/tables/{id}/tags` | 后台 | `str.layout.manage` | 发放或更换 QR / NFC 标签，返回一次性明文令牌供打印或写卡 |
| GET | `/str/tags/{token}` | 任何人 | 公开 | 桌位标签 → 桌位公开信息；失效返回 410 `STR_TAG_REVOKED` |
| GET | `/plt/audit` | 后台 | `plt.audit.view` | 按操作人、对象、时间筛选 |

**令牌**：随机 32 字节，`Authorization: Bearer`。APP 会话 30 天、ADMIN 会话 12 小时（都可配置）。每次请求查 `auth_session` 并实时读取员工状态和权限点，所以停用员工、改权限立即生效。员工停用时撤销其全部 ADMIN 会话。

**扫码内容格式**（扫码适配器返回文本，小程序统一解析后只跳转页面）：
- 桌位标签：`https://<域名>/t/<token>`（正式小程序配置为"扫普通链接二维码打开小程序"；H5 中解析出 token）
- 后台登录：`bg:login:<ticket>`；员工邀请：`bg:invite:<code>`；身份码：`bg:id:<token>`

**密钥**：新增环境变量 `APP_SECRET`（手机号加密），只放 `.env`；`.env.example` 写占位说明；生产环境缺少时启动失败。

## 4. 事件

| 事件 | payload | 订阅方 |
|---|---|---|
| `USER_REGISTERED` | user_id | DAT（S9） |
| `USER_DELETED` | user_id | 各模块清理个人数据（GAM 想玩清单等，后续切片） |
| `STAFF_BOUND` / `STAFF_DISABLED` | staff_id, user_id, store_id, role_id | PLT 推送（S8） |
| `TABLE_SERVICE_CHANGED` | table_id, service_status, reason | 已在 events.md |
| `TABLE_TAG_ISSUED` | table_id, kind | — |

payload 只含 ID，不含昵称、手机号。

## 5. 前端

| 终端 | 页面 / 组件 | 说明 |
|---|---|---|
| 小程序 | 登录态与会话存储（`services/session.ts`），请求自动带令牌，401 时回到登录 | 令牌存在适配层 storage |
| 小程序 | C-15 登录与资料 | 模拟登录选择演示身份；昵称、头像、手机号授权（模拟） |
| 小程序 | C-11 我的 | 资料、身份码（每分钟刷新）、隐私设置、注销 |
| 小程序 | C-05 桌位页 | S2 只显示桌号、桌型、是否停用 |
| 小程序 | 扫码路由 `services/scanRouter.ts` | 解析码值 → 打开对应页面，不直接触发操作 |
| 小程序 | 后台登录确认页、员工邀请确认页 | 扫码后打开，手动确认 |
| 小程序 | 启动页 | 按是否有员工身份决定默认模式（IA §1），并记住上次选择 |
| 小程序 | S-01 桌况（S2 版） | 桌位列表（编号、桌型、停用状态），有权限时可停用 / 恢复 |
| 后台 | 登录页 | 显示登录二维码并轮询；开发环境提供"模拟扫码" |
| 后台 | 菜单按权限点过滤；M-04 门店（门店信息、营业时间、切日时刻、桌型、桌位、货架、标签发放与打印） | 地图编辑在 S10 |
| 后台 | M-09 员工（员工、邀请码、按编号添加、角色与权限点） | — |
| 后台 | M-12 审计 | 列表 + 筛选 |

## 6. 适配层

| 能力 | 前端 | 后端 |
|---|---|---|
| 登录 | `auth.login()` mock：选择演示身份 | 新增 `app/iam/adapters/wechat.py`：`exchange_code(code) → openid, unionid`；mock 把 `mock:<名字>` 映射为稳定的模拟 openid；weapp 实现留给接手方；生产环境禁用 mock |
| 手机号 | 新增 `auth.getPhoneCode()` | `exchange_phone_code(code) → phone`，mock 返回演示号码 |
| 扫码 | 已有 `scan.scan()` | — |

## 7. 测试策略

| 验收用例 | 测试方式 |
|---|---|
| S2-AC-01 | pytest 并发：5 个连接同时首次登录 |
| S2-AC-02、11 | pytest：注销后再登录；检查数据库、日志、事件中没有手机号原文 |
| S2-AC-03~06、13、14 | pytest 接口测试：权限点、需原因、停用、最后一名店长、扫码登录状态机、邀请码只能用一次 |
| S2-AC-07 | pytest 单元：营业日边界（05:59 / 06:00、跨午夜、跨月） |
| S2-AC-08、09 | pytest：标签更换、动态码过期；Playwright：扫码路由打开正确页面 |
| S2-AC-10 | pytest：审计查询 |
| S2-AC-12 | pytest：种子重复导入；CI 冒烟测试改为先模拟登录 |
| 权限覆盖 | 一个测试遍历所有路由，确认每个员工接口都声明了权限依赖 |

## 8. 风险与备选

| 风险 | 备选 |
|---|---|
| 每次请求查会话和权限的开销 | 数据量很小，先直接查；以后需要时加短时缓存，并在改权限时失效 |
| 真实微信"扫普通链接二维码打开小程序"需要域名和后台配置 | 写进交接文档（S11）；MVP 用 H5 链接 |
| 小程序端没有原生的后台扫码登录体验 | 二维码内容是普通文本，用小程序的扫码打开确认页即可，不依赖微信开放平台 |
| 手机号加密密钥丢失会导致无法解密 | 只影响手机号显示；密钥轮换方案在 S11 交接文档中说明 |

## 9. 规格中未写、由本方案确定的技术细节（请审核）

- **能登录后台的人**：所有在职员工都能扫码登录后台，菜单和接口按各自的权限点过滤（店员登录后能看到的，大致就是 M-03 现场管理等有权限的页面）。
- **会话有效期**：小程序 30 天，后台 12 小时；邀请码 24 小时；后台登录二维码 2 分钟；身份码 60 秒。都是配置项。
- **桌型**：做成门店可维护的列表（如"标准桌""大桌"），种子数据里只放演示用的桌型名称，没有价格。
