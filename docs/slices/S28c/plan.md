# S28c 数据字典 — 技术方案（plan）

> 状态：已审核（自审） · 更新：2026-12-22 · 对应规格：[spec.md](spec.md)

## 1. 涉及模块

| 模块 | 改动 |
|---|---|
| plt | 两张表、`service/dicts.py`（读取、校验、修改）、公开接口；通知文字改读字典 |
| gam、txn | 采购渠道、维护类型、团购平台改为校验字典；去掉对应 CHECK 和固定枚举 |
| agt、ops、dat、gam | 删除自己写的显示名，改读字典 |
| packages/labels | 改为生成的内置默认值 + 取值函数 |
| admin-web、miniapp | 删除页面里的名称和颜色映射；后台加字典维护页 |

PLT 不导入业务模块。PLT 只管字典本身；"值是否可用"由使用方调用 `dicts.ensure_active(type, value)`。

## 2. 数据库

迁移 `20261222_plt_sys_dict`（0060）：

| 表 | 字段 |
|---|---|
| `plt.sys_dict_type` | `code` varchar(48) 主键；`name`；`module`；`extendable`；`color_mode`（CHECK：`EDITABLE` / `LOCKED` / `NONE`）；`sort` |
| `plt.sys_dict_data` | `type_code` + `value` 联合主键；`label`、`label_en`、`label_ja`；`color`（CHECK：6 种，可空）；`sort`；`active`；`is_system`；`required`；`version`；`updated_at` |

- 部分唯一索引：同一 `type_code` 下 `active` 的 `label` 唯一。
- 去掉 `gam.game_copy` 采购渠道、`gam.maintenance_record.kind` 的 CHECK。其余 CHECK 全部保留。
- 初始数据写在迁移里；`voucher_type`、`voucher_redemption`、`reconciliation_batch` 里已有的其他平台代码一并补入。
- 降级：发现自定义值就报错停止；没有则恢复 CHECK、删表。

## 3. 默认值只有一个来源

- `backend/app/plt/dict_defaults.py`：当前版本全部内置类型和值，用于"恢复默认"、测试和生成前端文件。
- `make api` 时同时生成 `packages/labels/src/defaults.gen.ts`，提交进库；CI 检查生成结果没有差异。
- 测试：执行完全部迁移的表内容 = 默认值文件；默认值文件的键值 = 各模块的枚举常量。以后新增枚举值，要改默认值文件并写一条迁移。

## 4. API

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/plt/dicts` | 公开 | 全部类型的值、三语名称、颜色、排序、启用；ETag 取内容摘要，支持 304 |
| GET | `/plt/dicts/manage` | `plt.config.manage` | 另含版本、是否系统内置、是否必须保留 |
| POST | `/plt/dicts/{type}/items` | `plt.config.manage` | 只限可扩展类型；幂等键 |
| PUT | `/plt/dicts/{type}/items/{value}` | `plt.config.manage` | 名称、颜色、排序、启用；幂等键 + `version` |
| POST | `/plt/dicts/{type}/items/{value}/reset` | `plt.config.manage` | 恢复默认；幂等键 + `version` |

- 新错误码：`PLT_DICT_NOT_EXTENDABLE`、`PLT_DICT_VALUE_INVALID`、`PLT_DICT_REQUIRED`、`PLT_DICT_LABEL_DUPLICATE`、`PLT_DICT_COLOR_LOCKED`，三语译文同步。
- 后端读取用进程内缓存，写入提交后清除（目前单进程部署；多进程时改为按版本号失效，与现有限制一致）。
- 采购渠道、维护类型在接口里由枚举变成带格式校验的字符串，前端类型随之重新生成。

## 5. 前端

- `packages/labels`：`dictLabel(type, value)`、`dictColor(type, value)`、`dictOptions(type)`，订阅更新的方式与 i18n 相同。网络和存储由两端注入，不直接碰平台接口。
- 小程序启动时、后台登录页加载时读取一次；缓存走各端已有的存储适配。
- 颜色映射：后台映射到 Pill 和 TDesign Tag 主题，小程序映射到 `tag--*`；小程序补灰、紫两种样式。
- 图标、流转、筛选顺序留在页面，只替换名称和颜色。
- `lint-i18n`：生成文件和字典调用豁免；从 `terms.ts` 删除只剩字典在用的译文。
- 字典维护页：左边按模块列类型，右边是值的表格；编辑弹窗同时显示三种语言，中文改了而译文没改时提示检查。可扩展类型才有"新增"按钮。

## 6. 替换顺序

表和接口 → 默认值与取值函数 → 后端显示名 → 后台 → 小程序。每一步都能单独运行测试；全部替换后再打开 AC-12 的源码扫描。

## 7. 测试

- pytest：AC-01~06、09~11、15，以及迁移升级 / 降级。
- 前端单元测试：语言回退、缓存回退、未知值和未知颜色（AC-07、08）；源码扫描（AC-12）。
- 浏览器：后台维护页、两端改名后的显示、团购平台新增到核销（AC-02~05、13、14）。

## 8. 风险

| 风险 | 办法 |
|---|---|
| 替换面大（43 个文件），漏改 | 源码扫描 + 按第 3 节逐行核对 |
| 首次打开增加一次请求 | 有缓存先显示缓存；304 不传内容 |
| 测试清表把字典清空 | 清理时保留字典两张表，改动过的测试自行还原 |
