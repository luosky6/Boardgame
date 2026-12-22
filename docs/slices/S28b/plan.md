# S28b 权限点资料与菜单存数据库 — 技术方案（plan）

> 状态：已审核（自审） · 更新：2026-12-22 · 对应规格：[spec.md](spec.md)

## 1. 涉及模块

| 模块 | 改动 |
|---|---|
| core | `permissions.py` 只留编码清单；`require_permission` 仍在加载时校验编码，拒绝时由 IAM 注册的名称查询取显示名（core 不依赖 iam） |
| iam | 三张新表、`service/permissions.py`、`service/menus.py`、启动核对、接口；`_staff_info`、角色校验改为与启用的权限点取交集 |
| admin-web | 侧栏和顶栏读接口；M-09 加两个分页 |

## 2. 数据库

迁移 `20261222_iam_permission_menu`（0059）：

| 表 | 字段 |
|---|---|
| `iam.permission` | `code` varchar(64) 主键；`label`、`label_en`、`label_ja`；`group_name`、`group_en`、`group_ja`；`sort`；`staff_default`；`requires_reason`；`active`；`version` |
| `iam.menu` | `code` varchar(32) 主键；`client`（CHECK：`ADMIN`，以后加 `STAFF`、`MANAGER`）；`placement`（`SIDEBAR` / `TOPBAR`）；`path`，与 `client` 唯一；`open_new`；`title`、`summary` 各三语；`icon`；`sort`；`visible`；`locked`；`version` |
| `iam.menu_permission` | `menu_code`、`permission_code` 联合主键，两个外键 |

- 步骤：建表 → 写入权限点 → 把 `role_permission` 里不认识的编码补成停用记录 → 加外键 → 写入菜单。
- 初始数据直接写在迁移里，不引用应用代码。菜单、权限点都是全店通用，不带 `store_id`。
- 降级：删外键和三张表，`role_permission` 不动。
- 以后新增权限点的迁移同时插入 `iam.permission`，需要时补 `role_permission`；写法放进 `docs/architecture/api-conventions.md`。

## 3. API

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/iam/permissions` | `iam.staff.manage` | 改为有类型的 `PermissionOut`，加三语、排序、启用、版本 |
| PUT | `/iam/permissions/{code}` | 店长角色 | 名称、分组、排序；幂等键 + `version` |
| GET | `/iam/menus/mine?client=ADMIN` | 任何员工 | 已按权限过滤、排好序；隐藏的带 `visible=false` |
| GET | `/iam/menus` | `iam.staff.manage` | 全部菜单，管理用 |
| PUT | `/iam/menus/{code}` | 店长角色 | 可改字段；幂等键 + `version` |

新错误码：`IAM_MENU_LOCKED`，三语译文同步。

## 4. 前端

- `menu.ts` 改为"编号 → 组件"的登记表和类型，不再写名称、权限。M-09 在登记表里始终存在。
- 菜单按登录者缓存在 `sessionStorage`，退出登录清掉；保存菜单后立即刷新。
- 名称统一用 `pickText({zh, en, ja})` 取当前语言，放 `packages/i18n`，S28c 复用。
- 去掉 `Staff.tsx` 的 `as unknown as Perm[]`。

## 5. 测试

- pytest：迁移前后对比（AC-01）、启动核对（AC-02、03）、接口与权限（AC-04~08、10）；读取前端登记表比对编号（AC-12）。
- 测试库清表时保留三张资料表，否则启动核对和外键会失败。
- 前端单元测试：语言回退、缺组件跳过、失败回退（AC-09、11）；浏览器走一遍 M-09 和侧栏。

## 6. 风险

| 风险 | 办法 |
|---|---|
| 外键挡住旧数据 | 迁移先补停用记录 |
| 启动核对让环境起不来 | 迁移在启动前执行；只有缺编码才拒绝 |
| 每次请求多查一张表 | 与现有角色权限查询合成一条联表查询 |
