# S1 工程骨架与管线 — 任务（tasks）

> 更新：2026-12-05 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：**已完成**（2026-12-05）。CI 首次全绿：https://github.com/luosky6/Boardgame/actions/runs/47501945466
- 阻塞：无

## 任务清单

- [x] T01 仓库与工具：Makefile、`.env.example`、pnpm workspace、uv 工程、`.editorconfig` —— 完成标准：`make lint` 能运行（即使还没有内容）
- [x] T02 core 基础层：配置、`Clock`、UUIDv7、`Money`、错误模型 —— 完成标准：S1-AC-10 单元测试通过
- [x] T03 JSON 日志、请求 ID、个人资料脱敏 —— 完成标准：S1-AC-06 通过
- [x] T04 数据库引擎、工作单元、多 schema 的 Alembic、PLT 初始迁移 —— 完成标准：S1-AC-02 通过
- [x] T05 健康检查 `/health`、`/ready`；开发鉴权占位依赖 —— 完成标准：S1-AC-13 通过
- [x] T06 审计、配置版本读取 —— 完成标准：单元和集成测试通过
- [x] T07 幂等机制和测试接口 —— 完成标准：S1-AC-05 通过
- [x] T08 outbox、分发器、订阅注册、重试与重放 —— 完成标准：S1-AC-03 通过
- [x] T09 调度器和 advisory lock —— 完成标准：S1-AC-04 通过
- [x] T10 import-linter 合约和违规样例 —— 完成标准：S1-AC-07 后端部分通过
- [x] T11 OpenAPI 导出、`packages/api-client` 生成 —— 完成标准：S1-AC-08 通过
- [x] T12 `packages/design-tokens` —— 完成标准：能生成两套主题变量
- [x] T13 小程序空壳：分包、标签栏占位页、适配层接口和 mock、ESLint 规则 —— 完成标准：S1-AC-07 前端部分、S1-AC-09 通过
- [x] T14 后台空壳：布局、菜单、占位页、显示健康状态 —— 完成标准：本地能打开
- [x] T15 Docker Compose、Dockerfile、Nginx（托管两个 H5 和后台的静态文件，反向代理后端） —— 完成标准：S1-AC-01 通过
- [x] T16 种子数据和备份命令 —— 完成标准：S1-AC-11、S1-AC-12 通过
- [x] T17 CI 流水线 —— 完成标准：S1-AC-14 通过
- [x] T18 文档：README 和 CLAUDE.md 的"常用命令"、`docs/architecture/api-conventions.md`、SPEC 路线状态 —— 完成标准：按 README 能从零启动

## 计划外改动
| 日期 | 任务 | 改动 | 原因 |
|---|---|---|---|
| 2026-12-05 | T04 | 新增 `plt.job_state` 表（调度器记录上次运行时间和错误） | 调度器需要跨进程判断执行间隔；已补到 erd.md |
| 2026-12-05 | T04 | `reset` 工具放在 `app/dbtools.py`，不放在 `app.core` | core 不能导入模块注册表（模块边界规则） |
| 2026-12-05 | T05 | S1 没有门店表，`current_store_id()` 用门店编码生成固定的 UUIDv5；S2 建门店表时，种子门店必须使用同一个 ID | 门店属于 STR 模块，S2 才建表 |
| 2026-12-05 | T01 | 提前启动 Compose 里的数据库服务，供 T04–T09 集成测试使用 | 集成测试需要真实 PostgreSQL |
| 2026-12-05 | T11 | `packages/api-client` 锁定 TypeScript 6 | TypeScript 7 不再提供编译器 API，openapi-typescript 无法运行 |
| 2026-12-05 | T13 | 小程序沿用 Taro 4.3.3 官方模板的版本组合：React 18、TypeScript 5、ESLint 8 | plan §8 的备选方案：Taro 尚未支持 React 19 / ESLint 9+ |
| 2026-12-05 | T13 | 顾客端、店员端各用自定义标签栏，不用原生 tabBar | 原生 tabBar 只能有一套且页面必须在主包，与两个分包冲突 |
| 2026-12-05 | T13 | 适配层多一个 `platform`（页面跳转、本地存储、提示） | 页面跳转也是 Taro 平台接口，按硬性规则 6 只能在适配层调用 |
| 2026-12-05 | T13 | 扫码 mock 改为"从演示码值中选择"，不是输入框 | Taro 的 showModal 输入框不跨端 |
| 2026-12-05 | T13 | NutUI 组件库暂不安装，只引入令牌生成的 NutUI 主题变量 | S1 占位页不需要组件；S2 第一次用组件时安装 |
| 2026-12-05 | T15 | 完整环境入口统一为 `http://localhost:8080`：`/m/` 小程序 H5、`/staff` 店员模式快捷入口、`/admin/` 后台 | 顾客端和店员端是同一个 Taro 应用（两个分包），只构建一份 H5 |
| 2026-12-05 | T15 | 关闭 uvicorn 自带的访问日志 | 它记录客户端 IP；访问日志改由 `app.access` 中间件输出 |
| 2026-12-05 | T15 | 新增 `tests/smoke`（Playwright）和 `make smoke` | S1-AC-01 的冒烟测试，CI 也用它 |
| 2026-12-05 | T14 | 小程序 HTTP 请求走适配层 `request`（Taro.request），只复用 api-client 的生成类型 | openapi-fetch 依赖浏览器 fetch / Request，小程序运行时没有 |
| 2026-12-05 | T16 | 种子数据只有配置项 `system.timezone`，没有门店 S001 | 门店表属于 STR，S2 建表时补门店种子 |
| 2026-12-05 | T16 | PLT 配置服务新增 `config.ensure_default`（全局默认不存在时才发布第一版） | 种子数据需要可重复执行 |
| 2026-12-05 | T17 | 首次 CI 冒烟失败：根目录 `.gitignore` 的 `.env.*` 把小程序的 `.env.development` / `.env.production` 也忽略了，CI 构建出的 H5 缺少环境变量而无法渲染。修正：这两个文件改为提交（只含公开参数），Taro 配置里给环境变量默认值 | 本地有这两个文件所以没发现；已用干净克隆复现并验证修复 |
