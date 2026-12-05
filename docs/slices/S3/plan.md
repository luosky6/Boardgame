# S3 桌游资产 — 技术方案（plan）

> 状态：**已审核**（2026-12-05，用户确认） · 更新：2026-12-05
> 对应规格：[spec.md](spec.md)（已冻结）

## 1. 涉及模块

| 模块 | 改动内容 | 对外新增的接口 / 事件 |
|---|---|---|
| GAM（新） | 作品、词表、版本、版本关系、资产与库存、标签凭证、归属货架与位置历史、批量导入、目录查询 | `gam.service`：`get_copy`、`resolve_asset_tag`、`get_title`、`search_titles`；事件 `ASSET_STATE_CHANGED`、`ASSET_TAG_BOUND`、`ASSET_TAG_REVOKED`、`GAME_CATALOG_IMPORTED` |
| STR | 公开接口补一个 `get_shelf(shelf_id)`（GAM 校验归属货架层、取编号） | 只读 |
| core | 权限点不变（`gam.catalog.manage`、`gam.copy.status` 已有） | — |

依赖方向：GAM → STR（只读货架），与 modules.md 一致。S6 再加 GAM → SES。

## 2. 数据库

迁移 `20261206_gam_init.py`（rev 0004），新建 schema `gam`；`app/registry.py` 加入 `gam`。erd.md §4 已按规格更新。

| 表 | 要点 |
|---|---|
| `game_title` | 按 erd §4；`kind` BASE/EXPANSION，CHECK：扩展必须有 `base_title_id`、基础作品必须为空；`base_title_id` 指向的作品必须是 BASE（服务层校验，扩展不能挂扩展）；唯一 `(store_id, code)`；`difficulty` CHECK 1~5；`min_players <= max_players`；`aliases text[]`；`listed` 默认 true；`version` 乐观锁 |
| `vocabulary_term` | `kind`(MECHANIC/STAFF_TAG)、`name`、`sort`、`active`；唯一 `(store_id, kind, name)` |
| `title_term` | 主键 `(title_id, term_id)` |
| `game_edition` | 唯一 `(store_id, code)`；`name`、`language`、`publisher` |
| `edition_relation` | 唯一 `(from_edition_id, to_edition_id, kind)`；CHECK from ≠ to；成环在服务层用递归查询拒绝 |
| `asset` | `store_id`、`code`、`asset_type`；唯一 `(store_id, code)` |
| `game_copy` | 主键 `asset_id`；`edition_id`、`status`（ON_SHELF/INSPECTION/MAINTENANCE/RETIRED，S6 再加 ON_TABLE/TO_RESHELVE）、`home_shelf_zone_id`（只存 ID，不建跨模块外键）、`note`、`version`；索引 `(edition_id)`、`(status)` |
| `tag_credential` | `asset_id`、`kind`(NFC/UHF/QR)、`value`、`status`、`bound_at`、`revoked_at`。NFC/QR 的 `value` 存随机令牌的 SHA-256；UHF 存规范化后的 EPC（大写十六进制）。部分唯一索引：`(kind, value) WHERE ACTIVE`、`(asset_id, kind) WHERE ACTIVE` |
| `asset_location_history` | `asset_id`、`location_type`（S3 只用 SHELF）、`location_id`、`from_at`、`to_at`；部分唯一 `(asset_id) WHERE to_at IS NULL` |
| `import_batch` | 按 erd §4，另存 `file_sha256` |

**编号分配**：同一父级下取当前最大编号 +1（G0001 → G0002；G0001 下扩展 E01 → E02；版本 V01；库存 C001）。并发用 `pg_advisory_xact_lock(hash(父级编号))` 串行化，再由唯一约束兜底。手工或导入指定的编号校验格式（必须以父级编号为前缀）和唯一性。

## 3. API

前缀 `/api/v1/gam`。写接口都带 `Idempotency-Key`；发放 NFC/QR 标签的接口例外（响应里有明文令牌，同 S2）。

| 方法 | 路径 | 调用方 | 权限 | 说明 |
|---|---|---|---|---|
| GET | `/titles` | 三端 | 公开 | 搜索与筛选：`q`（名称、别名、编号）、`players`、`max_difficulty`、`max_duration`、`mechanic`（词 ID，可多个）、`kind`；顾客只看 `listed`；每项带 `available_count`（在架盒数） |
| GET | `/titles/{id}` | 三端 | 公开 | 详情：基础信息、词、版本、所属基础作品、扩展列表、版本关系、在架盒数 |
| POST / PUT | `/titles`、`/titles/{id}` | 后台 | `gam.catalog.manage` | 新建 / 修改作品（含词、扩展所属基础作品） |
| POST / PUT | `/editions`、`/editions/{id}` | 后台 | 同上 | 版本 |
| POST / DELETE | `/edition-relations`、`/edition-relations/{id}` | 后台 | 同上 | 版本关系（关系不是历史数据，允许删除，留审计） |
| GET / POST / PUT | `/vocabulary`、`/vocabulary/{id}` | 公开读 / 后台写 | 同上 | 词表；改名、停用 |
| GET | `/copies` | 店员、后台 | 在职员工 | 库存列表：`q`、`status`（默认不含 RETIRED）、`title_id`、`shelf_zone_id`；分页按 api-conventions §8 |
| GET | `/copies/{id}` | 店员、后台 | 在职员工 | 库存详情：版本、作品、状态、归属货架层、有效标签、位置历史 |
| POST | `/copies` | 后台 | `gam.catalog.manage` | 新入库（指定版本、盒数或编号、归属层） |
| PUT | `/copies/{id}` | 后台 | 同上 | 改归属货架层、备注（写位置历史） |
| POST | `/copies/{id}/status` | 两端 | `gam.copy.status`；退役需 `gam.catalog.manage` 且必须填原因 | 状态转换，按规格 §4.4 校验 |
| POST | `/copies/{id}/tags` | 后台 | `gam.catalog.manage` | `{kind: NFC/QR}` → 一次性明文链接 `{PUBLIC_BASE_URL}/g/<令牌>`；`{kind: UHF, epc}` → 登记 EPC。同类旧凭证同时撤销 |
| POST | `/tags/{id}/revoke` | 后台 | 同上 | 撤销凭证 |
| GET | `/tags/{token}` | 任何人 | 公开 | 盒子标签 → 库存公开信息（编号、作品、版本、状态）；失效 410 `GAM_TAG_REVOKED` |
| POST | `/imports/preview` | 后台 | `gam.catalog.manage` | `{file_name, content}`（CSV 文本，≤2 MB）→ 新建 / 匹配数量、逐行错误和提示；不写库 |
| POST | `/imports` | 后台 | 同上 | 同样的请求体 → 整批导入（同一事务）；有错误则 400 并返回逐行错误 |
| GET | `/imports/template` | 后台 | 同上 | 下载 CSV 模板（带 BOM，方便 Excel 打开） |

- CSV 用 JSON 字符串上传，而不是 multipart：不新增 `python-multipart` 依赖，OpenAPI 生成的类型也能直接用。300 盒的文件约 40 KB。
- 导入的解析和匹配只在后端（规格 §4.7），前端只负责读文件、展示预览。

## 4. 事件

| 事件 | payload | 订阅方 |
|---|---|---|
| `ASSET_STATE_CHANGED` | copy_id, from_status, to_status, reason | —（已在 events.md） |
| `ASSET_TAG_BOUND` / `ASSET_TAG_REVOKED` | asset_id, kind | —（不含令牌和 EPC） |
| `GAME_CATALOG_IMPORTED` | batch_id, created_titles, created_editions, created_copies | — |

导入不逐盒发事件，只发一条批次事件。

## 5. 前端

| 终端 | 页面 / 组件 | 说明 |
|---|---|---|
| 小程序 | C-02 桌游库 | 搜索；筛选人数、难度上限、时长上限、机制；每款显示"几盒可用" |
| 小程序 | C-03 桌游详情 | 区块：头部（含推荐标签）、基础信息、规则简介与教学链接、扩展与兼容、在店"几盒可用"。区块做成独立组件，按 IA §4 顺序排列，S6 / S10 再加区块 |
| 小程序 | S-05 桌游 | 库存列表：状态标签页（在架 / 检查 / 维修，S6 再加在桌、待归位）、搜索、扫一扫 |
| 小程序 | S-06 库存详情 | 编号、作品版本、状态、归属货架层、标签、位置历史；送检、送修、上架（填备注） |
| 小程序 | 扫码路由 | 新增盒子标签 `{base}/g/<令牌>`：顾客模式 → C-03，店员模式 → S-06 |
| 后台 | M-05 桌游 | 标签页：作品（列表、编辑、词、扩展、版本、版本关系、详情页内容）、库存（列表筛选、入库、归属层、标签发放 / 撤销、状态、退役）、词表、导入（模板下载 → 选择文件 → 预览 → 确认导入） |
| Nginx | `/g/<令牌>` | 跳到小程序 C-03（带 `tag` 参数），C-03 在店员模式下转到 S-06 |

## 6. 适配层

| 能力 | 做法 |
|---|---|
| 碰盒子 NFC | 已有 `scan.onNfc` / `scan.scan()`；mock 仍是粘贴码值。码值格式与桌位标签一致，只是路径为 `/g/` |
| 读取 UHF EPC | 不涉及：MVP 由店长在后台手工输入 EPC |

## 7. 测试策略

| 验收用例 | 测试方式 |
|---|---|
| S3-AC-01、02、03、12 | pytest：用生成的 300 盒 CSV 导入、重复导入、错误行、词表外的词；导入在一个事务内（出错后数据库无残留） |
| S3-AC-04、05 | pytest：NFC 更换后旧令牌 410；EPC 重复绑定被拒绝；并发绑定同一 EPC 只有一个成功 |
| S3-AC-06、07 | pytest：状态机全部合法 / 非法转换；退役需原因；店员 403 |
| S3-AC-08 | pytest：扩展编号、扩展挂扩展、关系成环 |
| S3-AC-09 | pytest：归属层变更写位置历史；不存在的货架层被拒绝 |
| S3-AC-10 | pytest：种子重复导入 |
| S3-AC-11 | pytest：筛选查询；Playwright 冒烟：C-02 搜索并打开 C-03，`/g/<令牌>` 打开详情 |
| 并发 | pytest：两个事务同时新建同一作品的版本，编号不重复 |
| 权限覆盖 | 沿用 S2 的路由遍历测试 |

## 8. 风险与备选

| 风险 | 备选 |
|---|---|
| 真实库存清单的列和规格模板不一致 | 先按模板整理；以后如有需要再加列映射 |
| ILIKE 搜索在数据多时变慢 | 300 盒规模无影响；以后加 `pg_trgm` 索引 |
| 封面图片存哪里 | S3 只存图片链接（`cover_url`），不做上传；上传和存储在 S11 交接时定 |

## 9. 规格中未写、由本方案确定的技术细节（请审核）

- **盒子标签链接**：`{PUBLIC_BASE_URL}/g/<令牌>`，Nginx 跳转到 C-03，店员模式自动转到 S-06。
- **导入用 JSON 上传 CSV 文本**，不用文件上传表单；单个文件上限 2 MB。
- **在架盒数**：只计 ON_SHELF 的库存（检查中、维修中、退役都不算）。
- **库存列表**：默认不显示退役的盒子，可以筛选查看。
- **作品"下架"**（`listed = false`）：顾客端不显示，店员端和后台照常显示；新建作品默认上架。
- **版本关系允许删除**（不是历史数据），删除留审计。
- **种子数据**：约 80 款虚构作品（其中约 15 个扩展），约 300 盒，分布在 4 个货架共 16 层；机制词约 15 个、推荐标签约 8 个。种子通过导入服务写入，同时检验导入功能。
