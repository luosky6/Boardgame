# 0002 后端：Python FastAPI 模块化单体 + PostgreSQL

- 状态：已采纳
- 日期：2026-12-05
- 关联：SPEC §7 / 议程 D3 / G8

## 背景
需要一个后端承载事务性很强的业务，包括计费、资金、席位并发等，同时要遵守严格的模块边界。后期还有数据分析和 IoT 网关，都适合用 Python 实现。

## 候选方案
1. **FastAPI + SQLAlchemy 2 + Alembic + Pydantic**：开发效率高，能自动生成 OpenAPI，数据分析和 IoT 也用同一种语言。缺点是模块边界只能靠目录结构和规范来约束。
2. **NestJS + Prisma/Drizzle**：前后端都用 TypeScript，框架自带模块化。缺点是数据分析和 IoT 还得另外用 Python。

## 决定
采用 FastAPI + SQLAlchemy 2.x + Alembic + Pydantic v2，数据库用 PostgreSQL。整个后端是一个模块化单体，每个业务域一个包，结构为 `backend/app/<模块>/`。

## 理由
- OpenAPI 由框架自动生成，前端类型从它生成即可，所以前后端不同语言也不影响类型共享。
- 和数据分析、IoT 网关使用同一种语言。
- SQLAlchemy 对事务、行锁、部分唯一索引的支持很完整。

## 代价与影响
- 模块边界要靠约定和检查来保证：每个模块只能导入其他模块的 `service` 公开接口，可以用 import-linter 这类工具在 CI 中检查。
- 时间统一用 UTC，金额统一用整数（单位：分）；这些规则在公共基础层统一实现。

## 复审条件
- 单进程性能成为瓶颈；
- 或者出现需要独立扩容的模块。
