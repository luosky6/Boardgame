# S11 交接包 — 规格（spec）

> 状态：**已冻结 v1（Agent 自助推进编写，自审通过，待用户复核）** · 更新：2026-12-06
> 需求 ID：M2（适配层替换说明）、M4（一条命令拉起）、M5（验收场景的自动化测试与手工测试脚本）、M6（他人可以接手）、PLT-04（运维） · 覆盖 AC：全部 MVP AC 的追溯（不新增业务 AC）
> 依赖切片：S1~S10b · 规则来源：SPEC §2.2、§13.1；[ADR 0004](../../architecture/adr/0004-mvp-dev-and-migration.md)、[ADR 0007](../../architecture/adr/0007-deployment.md)

## 1. 目标

接手方只看仓库里的文档，就能：

1. 在一台 Linux 服务器上部署**验收环境**（模拟适配器、演示数据），用浏览器走完三端，并跑通冒烟测试和恢复演练；
2. 在本机跑完全部检查，并看到每条 MVP 验收场景（AC）由哪些自动化测试覆盖，再按手工测试脚本逐条验收；
3. 知道上**正式环境**前必须完成的事：实现哪些正式适配器、微信后台和支付商户要配什么、HTTPS 和备案；
4. 按运维手册做日常检查、备份恢复、升级、处理失败的事件和定时任务。

## 2. 非目标

- 实现微信登录、微信支付、订阅消息、群机器人、NFC 的正式适配器（接手方完成，M2）。
- 选云厂商、买域名、备案、申请证书和支付商户号。
- 多实例部署、对象存储异地备份（open-questions 67 已记）。
- 真机上的微信小程序发布。

## 3. 部署

### 3.1 两种环境

| 环境 | APP_ENV | 适配器 | 用途 | 访问控制 |
|---|---|---|---|---|
| 验收环境 | `dev` | 全部 mock | 演示、验收、培训 | **必须**放在内网、VPN 或外层访问控制之后：模拟登录可以选店长身份 |
| 正式环境 | `prod` | 登录、支付必须是正式实现（启动检查拒绝 mock） | 营业 | 公网 HTTPS |

### 3.2 服务器叠加配置

- 新增 `infra/docker-compose.server.yml`，叠加在 `infra/docker-compose.yml` 上使用：
  - 数据库不映射宿主机端口；所有服务 `restart: unless-stopped`；
  - Web 同时监听 80 和 443：配置了证书目录（`TLS_CERT_DIR`，内含 `fullchain.pem`、`privkey.pem`）时 80 跳转 443；
  - 端口可配置（`WEB_PORT`、`WEB_TLS_PORT`）。
- Nginx 配置拆成"站点路由"（`app-locations.conf`）和两种入口（`default.conf` 只有 HTTP；`tls.conf` HTTPS + 80 跳转），路由只写一处。
- 选择叠加文件：`.env` 里的 `COMPOSE_FILES`（默认只有基础文件）；Makefile 和 `scripts/` 里的备份、恢复脚本都按它调用 Compose。
- 基础 Compose 把支付、通知、群机器人的适配器配置（`PAY_PROVIDER`、`PAY_TIMEOUT_MINUTES`、`NOTIFY_PROVIDER`、`GROUP_BOT_PROVIDER`、`GROUP_BOT_WEBHOOK`）也传给后端（之前漏传，M-13 显示的始终是默认值）。

### 3.3 文档

`docs/handover/deployment.md`：服务器要求、获取代码、`.env` 全部配置项说明、验收环境部署步骤、HTTPS、正式环境前置条件、升级步骤、卸载。

## 4. 测试与验收

- `scripts/ac_trace.py`：从 `acceptance.md`（项目级 AC）、各切片 `spec.md`（切片用例及其覆盖的项目级 AC）、测试代码与 CI（引用的切片用例编号）生成追溯；任何一条 MVP AC 没有自动化测试时失败。加入 `make lint` 和 CI。
- `scripts/check_links.py`：检查 Markdown 文档里的相对链接都指向存在的文件。加入 `make lint` 和 CI。
- `make verify`：本机一条命令跑完 lint（含上面两项）、全部测试、API 类型是否最新、微信小程序构建。
- `docs/handover/testing.md`：各类测试怎么跑、测试库、冒烟、恢复演练；追溯表（由脚本生成）。
- `docs/handover/manual-tests.md`：手工测试脚本，按项目级 AC 分组：前置数据、演示账号、步骤、预期，接手方在验收环境逐条打勾。

## 5. 小程序迁移

`docs/handover/miniapp-migration.md`：从 H5 到正式微信小程序的步骤 —— AppID 与项目配置、`TARO_APP_ADAPTER=weapp`、前后端每个正式适配器要实现的接口与注意事项、服务器域名和业务域名、桌位 / 盒子 / 订单码链接改为"扫普通链接二维码打开小程序"、订阅消息模板、分包体积、NFC 只支持安卓、实时信号改轮询、后台扫码登录、提审前检查。

## 6. 运维

`docs/handover/operations.md`：日常检查（M-13 系统状态、M-11 数据质量、备份）、日志（结构化、不含个人资料、按请求 ID 查）、备份与恢复演练、升级与回滚、失败事件与定时任务、换域名后重发桌位标签、`APP_SECRET` 不能随意更换（手机号加密）、常见故障处理。

## 7. 交接清单与根目录文件

- `docs/handover/README.md`：交接包入口与交接清单（接手方逐项确认）。
- `CONTRIBUTING.md`：开发流程、切片文档、提交规范、DoD 的入口（指向 CLAUDE.md，不复制）。
- `CHANGELOG.md`：按切片列出 MVP 的版本（S1~S11）。
- README：当前状态、文档导航加上交接包。

## 8. 验收用例

| ID | 场景 | 预期 |
|---|---|---|
| S11-AC-01 | 服务器叠加配置 + 自签证书 | 数据库端口不对外；`https://` 能打开三端；`http://` 跳转到 `https://`；后端收到全部适配器配置（M-13 显示） |
| S11-AC-02 | 追溯脚本 | 每条 MVP AC 至少一个带自动化测试的切片用例；删掉某个测试引用时脚本失败；CI 执行 |
| S11-AC-03 | 文档链接检查 | 全部相对链接有效；CI 执行 |
| S11-AC-04 | `make verify` | 一条命令跑完本机全部检查 |
| S11-AC-05 | 按文档演练部署 | 从干净克隆按 deployment.md 部署验收环境（含 HTTPS），冒烟全部通过，恢复演练通过 |
| S11-AC-06 | 正式环境启动检查 | `APP_ENV=prod` 且登录或支付是 mock、或 `APP_SECRET` 太短时后端拒绝启动（已有测试，追溯表列出） |
