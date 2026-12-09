# 桌游店数字化运营系统

为一家实体桌游店开发的自有数字化运营系统，包括三部分：

- **微信小程序**：顾客和店员共用一个小程序，按角色显示不同功能。
- **店长 Web 后台**：供店长管理门店。
- **后端与数据库**：支撑以上两端。

系统覆盖从预约、锁桌、入桌、桌游在桌与归位、租借、个人结账到释放桌位的完整营业流程，同时积累可信的经营数据。硬件（UHF RFID）按阶段逐步接入。

## 当前状态

MVP（S1~S11）已完成：三端全部页面、后端全部业务规则、自动化测试与 CI、部署与交接文档。微信登录、支付、订阅消息、扫码等平台能力目前是模拟实现，迁移成正式小程序时替换。**接手部署、测试、迁移请从 [交接包](docs/handover/README.md) 开始。** 进度见 [SPEC.md](SPEC.md) 的开发路线表，变化见 [CHANGELOG.md](CHANGELOG.md)。

## 快速启动

### 只想看效果：Docker

需要：Docker（含 Compose 插件）和 make。

```bash
cp .env.example .env
```

```bash
make up
```

这是本机的 dev 环境。服务器上的验收环境（test）和正式环境（prod）用 `make up env=test`、`make up env=prod`，配置和分支自动部署见 [deployment.md](docs/handover/deployment.md)。

启动后打开：

| 地址 | 内容 |
|---|---|
| http://localhost:8080/m/ | 小程序 H5（顾客模式，页面里可以切换到店员模式） |
| http://localhost:8080/staff | 小程序 H5（店员模式） |
| http://localhost:8080/admin/ | 店长后台 |
| http://localhost:8080/docs | 后端接口文档 |
| http://localhost:8080/health | 健康检查 |

第一次构建需要几分钟。导入演示门店、桌位和账号：`make seed-up`。停止：`make down`。服务器部署（HTTPS）见 [deployment.md](docs/handover/deployment.md)。页面上显示"后端状态：正常"即启动成功。

### 本机开发

另外需要：[uv](https://docs.astral.sh/uv/)、Node.js 24 以上、pnpm 12。

```bash
cp .env.example .env
```

```bash
make install
```

```bash
make dev
```

`make dev` 会启动数据库容器、执行迁移，然后同时运行后端（:8000）、小程序 H5（http://localhost:10086/m/）和后台（http://localhost:5173/admin/），改代码自动刷新。第一次还要执行 `make seed` 导入种子数据。提交前执行 `make verify` 跑完全部本机检查。

常用命令见 `make help` 和 [CLAUDE.md](CLAUDE.md)「常用命令」。

> Linux 上如果执行 docker 提示没有权限，把当前用户加入 docker 组后重新登录：`sudo usermod -aG docker $USER`。

## 文档导航

| 文档 | 用途 |
|---|---|
| [SPEC.md](SPEC.md) | 项目总纲：目标、范围、需求清单、路线和进度。**请先读这份** |
| [docs/handover/](docs/handover/README.md) | **交接包**：部署、测试与追溯、手工验收、小程序迁移、运维 |
| [CLAUDE.md](CLAUDE.md) | 编码 Agent 的工作约定和硬性规则 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 继续开发的流程入口 |
| [docs/domain/](docs/domain/) | 业务规则：术语、核心流程、状态机、会员、计费、资产 |
| [docs/architecture/](docs/architecture/) | 架构总览、技术栈、数据模型、事件、接口约定、非功能要求、ADR |
| [docs/quality/](docs/quality/) | 验收场景和测试策略 |
| [docs/data/](docs/data/) | 指标字典和埋点规范 |
| [docs/ui/](docs/ui/) | 页面清单与设计 |
| [docs/iot/](docs/iot/) | RFID 方案与实验 |
| `docs/slices/` | 每个开发切片的 spec（规格）/ plan（方案）/ tasks（任务） |
| [docs/templates/](docs/templates/) | 文档模板 |
