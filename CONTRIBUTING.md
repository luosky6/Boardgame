# 参与开发

本文件只给入口，规则本身写在下面链接的文档里（一个事实只写在一处）。

## 开始之前

1. 按 [README.md](README.md)「本机开发」装好环境：`make install`、`make dev`、`make seed`。
2. 读 [SPEC.md](SPEC.md)（目标、需求 ID、路线）和 [术语表](docs/domain/glossary.md)。
3. 读 [CLAUDE.md](CLAUDE.md)：工作流程、**硬性规则**、完成定义（DoD）、常用命令。人和编码 Agent 遵守同一套约定。
4. 架构与模块边界：[overview.md](docs/architecture/overview.md)、[modules.md](docs/architecture/modules.md)、[api-conventions.md](docs/architecture/api-conventions.md)。

## 开发流程

1. **切片**：每项工作属于 SPEC 路线表里的一个切片，在 `docs/slices/<切片>/` 写 `spec.md`（规格，含验收用例 `<切片>-AC-NN`）、`plan.md`（方案）、`tasks.md`（任务）。模板在 [docs/templates/](docs/templates/)。规格冻结后才写代码。
2. **业务规则**：规格没覆盖或有冲突时先问店长 / 负责人，不自己定。暂时按默认值实现的，登记到 [open-questions.md](docs/quality/open-questions.md)。业务规则的变化写进 `docs/domain/`，并在 SPEC 变更记录登记；技术选型的变化写 ADR（[docs/architecture/adr/](docs/architecture/adr/)）。
3. **测试**：每个验收用例都要有自动化测试，测试说明里写上用例编号（如 `（S4-AC-03）`），追溯脚本据此检查覆盖（[testing.md](docs/handover/testing.md) §7）。
4. **接口变更**：后端接口改了以后执行 `make api`，提交生成的 `packages/api-client`。前端 API 类型不手写。
5. **数据库变更**：`make migration module=<模块> name=<说明>` 生成迁移，人工审查后提交；不手动改表。
6. **提交前**：`make verify` 全部通过；涉及页面的改动在完整环境跑一遍 `make smoke`。
7. **提交信息**：用中文写，引用需求 ID 或切片编号，例如 `SES-04: 顾客按编号绑定接口`。
8. **完成**：`tasks.md` 全部勾选，受影响的文档（erd、events、modules、state-machines 等）已更新，SPEC 路线表状态已改，[CHANGELOG.md](CHANGELOG.md) 已记录，CI 全绿。

## 代码在哪里

| 部分 | 位置 |
|---|---|
| 后端模块 | `backend/app/<模块>/`，对外只通过 `service/` 和事件 |
| 后端测试 | `backend/tests/<模块>/` |
| 小程序页面 | `apps/miniapp/src/{customer,staff}/`；平台能力只在 `apps/miniapp/src/adapters/` |
| 后台 | `apps/admin-web/src/pages/` |
| 部署 | `infra/`、`scripts/`、`Makefile` |
| 冒烟测试 | `tests/smoke/` |
