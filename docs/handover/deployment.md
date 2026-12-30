# 部署手册

> 状态：生效 · 更新：2026-12-14 · 关联需求：M4、M6、PLT-04、IAM-06 · SPEC：§2.2、§13.1 · 切片：[S11](../slices/S11/spec.md)

本手册说明怎样在一台 Linux 服务器上部署系统。先部署**验收环境**，按 [manual-tests.md](manual-tests.md) 验收；正式环境还要先完成第 7 节的前置条件。

## 1. 三套环境

| 环境 | 用法 | 配置文件 | 后端 `APP_ENV` | 平台能力 | 用途 | 访问控制 | 默认端口 | 分支 |
|---|---|---|---|---|---|---|---|---|
| dev | `make up`（默认） | `.env` | `dev` | 全部模拟（mock） | 本机开发；服务器上的开发环境 | 本机无；服务器上**必须**设站点密码 | 8080；数据库 127.0.0.1:5433 | 不自动部署（手工 `make up`） |
| test（验收环境） | `make up env=test` | `.env.test` | `dev` | 全部模拟（mock） | 演示、验收、培训 | **必须**设置站点密码（第 3.3 节）：模拟登录可以直接选店长身份 | 8090（HTTP），可加 HTTPS | `dev` 分支自动部署 |
| prod（正式环境） | `make up env=prod` | `.env.prod` | 固定 `prod` | 登录、支付必须是正式实现，否则后端拒绝启动 | 营业 | 公网 HTTPS | 80 / 443 | `release` 自动部署 |

三套环境用同一套镜像和基础 Compose 文件，各叠加自己的环境文件（ADR 0010）：

| 文件 | 内容 |
|---|---|
| `infra/docker-compose.yml` | 公共部分：数据库、后端、Web、自动备份 |
| `infra/docker-compose.dev.yml` | 数据库映射宿主机 `127.0.0.1:DB_PORT`（默认 5433，外网连不到）并建测试库；Web 端口；重启策略 `RESTART_POLICY`（本机默认 `no`，服务器上设 `unless-stopped`） |
| `infra/docker-compose.test.yml` | 站点密码必填；数据库不对外；自动重启；Web 只有 HTTP |
| `infra/docker-compose.prod.yml` | `APP_ENV` 固定 `prod`；站点密码清空；数据库不对外；自动重启 |
| `infra/docker-compose.tls.yml` | HTTPS（80 跳转 + 443、挂证书）：prod 总带上；test 有域名时在 `.env.test` 设 `COMPOSE_EXTRA_FILES=infra/docker-compose.tls.yml` |

三套环境的 Compose 项目名分别是 `boardgame`、`boardgame-test`、`boardgame-prod`，容器、数据卷、网络互不影响；备份目录分别是 `backups/`、`backups/test/`、`backups/prod/`。**同一台服务器可以同时跑三套**：每套一个部署目录，端口不同。服务器上跑 dev 时，`.env` 照 `.env.example` 写，另设 `SITE_PASSWORD`、`WEB_PORT`、`PUBLIC_BASE_URL` 和 `RESTART_POLICY=unless-stopped`。

所有 `make` 命令都接受 `env=`，例如 `make backup env=prod`、`make logs env=test`；任意 Compose 子命令用 `make compose env=<环境> args="<子命令>"`。直接运行 `scripts/` 里的脚本时用 `BG_ENV=<环境>` 指定。

## 2. 服务器要求

| 项 | 要求 |
|---|---|
| 系统 | 64 位 Linux（在 Ubuntu 24.04 / Arch 上验证过） |
| 配置 | 单店：2 核 4 GB 内存、40 GB 磁盘足够（首次构建镜像时内存占用最高） |
| 软件 | Docker Engine 与 Compose 插件 **2.24 以上**（叠加文件用到 `!reset`、`!override`）；`make`；`git` |
| 网络 | 能访问 Docker Hub 和 npm、PyPI 镜像（构建镜像时）；对外开放 80、443 |
| 时间 | 系统时钟准确（NTP）；容器内一律 UTC，展示时换算成上海时间 |
| 权限 | 执行 `make` 的用户在 `docker` 组里（`sudo usermod -aG docker <用户>` 后重新登录）；备份、恢复脚本也可以用 `DOCKER="sudo docker"` 运行 |

跑冒烟测试还需要 Node.js 24 以上和 pnpm 12（可以在另一台电脑上对服务器跑，见第 5 节）。

检查 Compose 版本：

```bash
docker compose version
```

## 3. 获取代码与配置

```bash
git clone <仓库地址> boardgame && cd boardgame
```

按要部署的环境复制配置样例（两套都部署就都复制）：

```bash
cp infra/env/test.env.example .env.test && chmod 600 .env.test
```

```bash
cp infra/env/prod.env.example .env.prod && chmod 600 .env.prod
```

环境文件不得提交到仓库，也不要发到聊天工具里。

### 3.1 配置项

下表"验收环境"指 `.env.test`，"正式环境"指 `.env.prod`。

| 配置项 | 验收环境 | 正式环境 | 说明 |
|---|---|---|---|
| `APP_ENV` | `dev` | 不用写（叠加文件固定为 `prod`） | `prod` 会做启动检查（第 7.4 节） |
| `APP_SECRET` | 建议也设置 | **必须**，至少 32 个字符的随机值 | 加密手机号等敏感字段。**设置后不能随意更换**，否则已加密的手机号无法解密（见 [operations.md](operations.md) §7） |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | 改成随机密码 | 改成随机密码 | 数据库**拥有者**账号，只在第一次启动时生效（之后改要进数据库改）。只用于迁移、授权、备份和恢复，应用本身不用它（见 `APP_DB_PASSWORD`） |
| `APP_DB_USER` / `APP_DB_PASSWORD` | `boardgame_app` / 建议设置随机值 | `boardgame_app` / **必须**，至少 16 个字符的随机值 | 应用运行时的**受限**数据库账号（[ADR 0011](../architecture/adr/0011-runtime-db-role.md)）：容器启动时迁移完成后自动建立并授权，只有增删改查，资金流水和审计日志不能改、不能删，也不能改表结构。改密码：改环境文件后重启后端即可 |
| `DATABASE_URL` / `TEST_DATABASE_URL` | 不用写 | 不用写 | 只给本机开发（`.env`）用；容器里的后端由 Compose 拼出连接串 |
| `LOG_LEVEL` | `INFO` | `INFO` | |
| `SCHEDULER_ENABLED` | `true` | `true` | 只控制定时任务，单实例保持 `true`。关闭后仍消费业务事件，包括付清后关闭玩家、释放桌位。至少保留一个运行调度的实例处理超时与退款查询 |
| `WECHAT_APP_ID` | `mock-app` | 小程序 AppID | |
| `WECHAT_AUTH_ADAPTER` | `mock` | `weapp` | 正式实现由接手方完成（[miniapp-migration.md](miniapp-migration.md) §3） |
| `PAY_PROVIDER` | `mock` | `wechat` | 同上 |
| ~~`PAY_TIMEOUT_MINUTES`~~ | 删除 | 删除 | S28d 起不再读取：改在后台「规则配置 → 密码与点单上限」设置（默认 5 分钟）。**原来改过这个变量的环境，升级后要在后台改成同样的值** |
| `NOTIFY_PROVIDER` | `mock` | `weapp` | 订阅消息 |
| `GROUP_BOT_PROVIDER` / `GROUP_BOT_WEBHOOK` | `mock` / 空 | `wecom` / webhook 地址 | 店员群机器人；webhook 等同密钥 |
| `WEATHER_PROVIDER` | `none` | `none`，或接入的天气服务 | 天气适配器（S13d）：`none` 时天气在后台手工录入或导入；接真实服务要在 `backend/app/dat/adapters/weather.py` 加实现，密钥只放环境变量；`mock` 只用于开发演示 |
| `RULES_LLM_PROVIDER` / `AGENT_LLM_PROVIDER` | `mock` | `mock` 或 `deepseek` | 桌游助手、门店助手的模型（S28e 起 Compose 会传给后端）；`mock` 不联网 |
| `AGENT_WEB_PROVIDER` | `mock` | `mock` 或 `deepseek` | 门店助手找规则时搜索、读取网页和下载规则书（S27f）；`mock` 不联网，用示例内容。`deepseek` 与模型共用密钥 |
| `RULES_DOWNLOAD_ALLOW_NETS` | 空 | 空 | 下载规则书时额外允许的地址段，逗号分隔。平时留空，只连公网地址；只有服务器上的代理把域名解析成假地址（如 198.18.x.x）时才填 `198.18.0.0/15` |
| `DEEPSEEK_API_KEY` | 空 | 用 `deepseek` 时必填 | 两个助手共用；只写在环境文件里。费用上限和单价在后台「规则配置 → 桌游助手」 |
| `APP_SESSION_DAYS` / `ADMIN_SESSION_HOURS` | 默认 | 默认 | 小程序、后台登录有效期 |
| `PUBLIC_BASE_URL` | `https://<验收域名>` | `https://<正式域名>` | 桌位、桌游盒、订单码链接的前缀。**换域名后要重新发放标签** |
| `DEFAULT_STORE_CODE` | `S001` | `S001` | 单店固定 |
| `SITE_USER` / `SITE_PASSWORD` | `boardgame` / **必须设置** | 留空 | 站点密码（第 3.3 节）。不能含冒号 |
| `ADMIN_INITIAL_PASSWORD` | `123456` | **必须**，至少 12 个字符的随机值，不能是 `123456` | 内置管理员 `admin` 的初始密码（第 5 节第 6 步）；首次登录必须改；忘记密码时重置回这个值。改密码接口不需要登录，正式环境用公开的默认值会让别人抢在店长之前接管 `admin`，所以启动检查拒绝 |
| `TARO_APP_ADAPTER` | `mock` | — | 只影响 H5 构建；正式小程序在本机构建时设为 `weapp` |
| `WEB_PORT` / `WEB_TLS_PORT` | `8090`；用 HTTPS 时 `80` / `443` | `80` / `443` | Web 对外端口；同一台服务器上的几套环境不能用同一个端口 |
| `COMPOSE_EXTRA_FILES` | 有域名时 `infra/docker-compose.tls.yml` | 不用写 | 额外叠加的 Compose 文件（空格分隔） |
| `TLS_CERT_DIR` | 用 HTTPS 时设置 | 证书目录 | 内含 `fullchain.pem`、`privkey.pem`（第 4 节） |
| `BACKUP_INTERVAL_HOURS` / `BACKUP_KEEP` / `BACKUP_HOST_DIR` | 默认 | 按需 | 自动备份间隔、保留份数、目录（默认 `backups/test/`、`backups/prod/`；相对路径以 `infra/` 为起点） |
| `COMPOSE_PROJECT_NAME` | 默认 `boardgame-test` | 默认 `boardgame-prod` | 决定数据卷名；**部署后不要改**，改了等于换一个空库 |
| `BGG_TOKEN` | 空 | 空 | 只在开发时生成种子目录用 |

生成随机值：

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 3.2 服务器上的叠加配置做了什么

test、prod 的叠加文件都：

- 数据库不映射宿主机端口，只在 Compose 内网可达；
- 全部服务 `restart: unless-stopped`，服务器重启后自动拉起。

prod 叠加文件另外在构建前端镜像时传 `VITE_MOCK_LOGIN=false`：后台登录页不显示"模拟扫码"，产物里也不带演示账号名（后端在 prod 本来就拒绝模拟登录）。dev、test 保留，验收要用演示身份登录。

HTTPS 叠加文件 `docker-compose.tls.yml`：Web 同时监听 80 和 443，80 只用于证书签发（`/.well-known/acme-challenge/`），其余跳转到 HTTPS；挂载 `TLS_CERT_DIR` 到容器的 `/etc/nginx/certs`。

Nginx 的站点路由只写在 `infra/nginx/app-locations.conf` 一处，日志、限流、压缩在 `http-common.conf`，安全头在 `server-common.conf`；`default.conf`（只有 HTTP）和 `tls.conf`（HTTPS）都引用它们。改完用 `make check-nginx` 检查（真实 Nginx 容器，不用构建镜像）。

- 限流按来源地址，超出返回 429：接口每秒 50 次、可突发 200 次，登录和改密码每秒 5 次、可突发 40 次。店内顾客共用一个公网地址；如果正常营业时出现 429，在 `http-common.conf` 和 `app-locations.conf` 里调大。
- 后端只认 Nginx 看到的来源地址。以后前面再加 CDN 或代理，要先用 realip 模块配置只信任那一层，否则所有顾客会被当成同一个地址限流。

`make` 的各个命令和 `scripts/` 里的备份、恢复脚本按同一套规则（`Makefile` 与 `scripts/compose.sh`）选文件、项目名和备份目录，只需要给出环境。旧配置里的 `COMPOSE_FILES` 已废弃，环境文件里还有它时命令会报错（迁移见第 9 节）。

### 3.3 站点密码（验收环境）

`.env.test` 里设置 `SITE_PASSWORD`（用户名 `SITE_USER`，默认 `boardgame`）后，打开任何页面都要先输入站点密码，没有密码的人连登录页都看不到：

- 页面用浏览器自带的 HTTP Basic 认证弹窗；通过后页面下发一个 Cookie，接口靠这个 Cookie 放行（接口的 `Authorization` 头放的是登录令牌，不能再用 Basic）；
- `/health`、`/ready`（监控）、`/api/v1/txn/callbacks/`（支付回调）不需要站点密码；
- 密码文件在 Web 容器启动时生成，改密码后 `make up env=test` 即可，所有人要重新输入；
- test 环境没设时 Compose 拒绝启动；prod 环境的叠加文件会把它清空，顾客直接打开。

## 4. HTTPS 证书

证书目录里需要两个文件：`fullchain.pem`（证书链）和 `privkey.pem`（私钥），目录权限 `700`。

**有域名（推荐）**：用 certbot 的 webroot 方式。首次签发时 Web 还没有证书无法启动，可以先用 standalone 方式：

```bash
sudo certbot certonly --standalone -d <域名>
```

```bash
sudo mkdir -p /etc/boardgame/certs && sudo cp -L /etc/letsencrypt/live/<域名>/{fullchain,privkey}.pem /etc/boardgame/certs/
```

续期时 Web 已在运行，ACME 校验文件放在容器内 `/var/www/acme`，可以给 Web 加一个挂载，或在续期钩子里短暂停 Web 后用 standalone。续期后复制证书并重载：

```bash
make compose env=prod args="exec web nginx -s reload"
```

**只在内网验收、没有域名**：可以用自签证书（浏览器会提示不安全，小程序不能用）：

```bash
mkdir -p certs && openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=boardgame.local" -keyout certs/privkey.pem -out certs/fullchain.pem
```

## 5. 部署验收环境（test）

1. 按第 3 节写好 `.env.test`：全部适配器 `mock`，`SITE_PASSWORD`；有域名时加 `COMPOSE_EXTRA_FILES=infra/docker-compose.tls.yml`、`TLS_CERT_DIR`、`WEB_PORT=80`、`WEB_TLS_PORT=443`、`PUBLIC_BASE_URL=https://<域名>`（没有域名见第 5.1 节）。
2. 启动（第一次构建需要几分钟）：

   ```bash
   make up env=test
   ```

3. 导入种子数据（演示门店、桌位、桌游目录、演示账号、虚构价格；可以重复执行）：

   ```bash
   make seed-up env=test
   ```

4. 检查：

   ```bash
   curl -fsS https://<域名>/health && curl -sI http://<域名>/m/ | head -3
   ```

   第一条返回 `{"status":"ok"...}`；第二条返回 `301` 跳转到 `https://`。再确认没有站点密码时页面返回 `401`：`curl -so /dev/null -w '%{http_code}' https://<域名>/m/`。

5. 浏览器打开：

   | 地址 | 内容 |
   |---|---|
   | `https://<域名>/m/` | 小程序 H5（顾客；首页可切换店员模式） |
   | `https://<域名>/staff` | 小程序 H5（店员） |
   | `https://<域名>/admin/` | 店长后台：扫码登录（验收环境可模拟扫码，选"演示店长"），或"账号密码"登录内置管理员 |
   | `https://<域名>/docs` | 后端接口文档 |

6. **内置管理员**：后台"账号密码"页签，账号 `admin`、密码 `ADMIN_INITIAL_PASSWORD`（默认 `123456`）登录，按提示改成新密码（至少 8 个字符）后进入后台。连续输错 5 次锁定 15 分钟。忘记密码：

   ```bash
   make compose env=test args="exec backend python -m app.dbtools reset-admin-password"
   ```

7. 在后台 **系统状态（M-13）** 确认：环境 `dev`、各适配器是 `mock`、调度器运行中、最近有备份。
8. 跑冒烟测试（在服务器或任一装了 Node.js 的电脑上，代码同一版本）：

   ```bash
   pnpm install --frozen-lockfile --filter @boardgame/smoke && pnpm --filter @boardgame/smoke install-browser
   ```

   ```bash
   SMOKE_BASE_URL=https://<域名> make smoke env=test
   ```

   自签证书再加 `SMOKE_IGNORE_HTTPS_ERRORS=1`；`.env.test` 里的站点密码会自动带上（在别的电脑上跑时设 `SMOKE_SITE_PASSWORD`）。冒烟会创建测试数据（开台、结账等），**不要对正式环境跑**。

9. 恢复演练（不碰正在用的库）：

   ```bash
   make restore-drill env=test
   ```

10. 按 [manual-tests.md](manual-tests.md) 逐条手工验收。

### 5.1 没有域名：只用 IP + 端口（验收环境）

test 环境默认就是只有 HTTP（不写 `COMPOSE_EXTRA_FILES`）：

- `.env.test` 里设 `WEB_PORT=<对外端口>`（默认 8090）、`PUBLIC_BASE_URL=http://<IP>:<端口>`，**必须**设 `SITE_PASSWORD`；不需要 `TLS_CERT_DIR`；
- 云服务器的防火墙或安全组放行这个端口；
- 站点密码和登录令牌是明文 HTTP 传输，只能用于演示验收，不能用于正式环境。

**国内服务器构建镜像**：服务器访问 GitHub、ghcr.io、PyPI、npm 官方源往往很慢或失败。环境文件里加下面几项，构建时改走国内镜像站（不设则用官方源；Python 包仍按 `uv.lock` 的哈希校验）：

| 配置项 | 示例（腾讯云） | 说明 |
|---|---|---|
| `UV_IMAGE` | 能拉到的同版本 uv 镜像 | 默认 `ghcr.io/astral-sh/uv:0.13.10` |
| `PYPI_FILES_MIRROR` | `https://mirrors.cloud.tencent.com/pypi/` | 替换 `uv.lock` 里的 `https://files.pythonhosted.org/` |
| `NPM_REGISTRY` | `https://mirrors.cloud.tencent.com/npm/` | 前端依赖源 |

Docker Hub 基础镜像用 Docker 守护进程的镜像加速（腾讯云：`/etc/docker/daemon.json` 写 `{"registry-mirrors": ["https://mirror.ccs.tencentyun.com"]}` 后重启 Docker）。内存不足 4 GB 时构建前端可能很慢，确认有交换分区。

## 6. 升级

配好自动部署（第 6.1 节）后，合并到对应分支即升级。手工升级：

```bash
git pull && make up env=<test|prod>
```

- 后端容器启动时自动执行数据库迁移（`alembic upgrade head`），迁移失败时后端起不来，旧数据不变。迁移之前先做启动检查（§7.4），配置不合格时不动数据库。
- 升级前先手工备份一次：`make backup env=<环境>`。
- 回滚：`git checkout <旧版本> && make up env=<环境>`（或把旧提交推到对应分支）只回滚代码；**迁移不自动降级**。新版本带了迁移时，回滚要用升级前的备份恢复（[operations.md](operations.md) §4）。
- 版本变化见 [CHANGELOG.md](../../CHANGELOG.md)。

### 6.1 分支自动部署

| 分支 | 部署到 | 条件 |
|---|---|---|
| `dev` | test 环境 | CI 全部检查（后端、前端、完整环境冒烟）通过 |
| `release` | prod 环境 | 同上；建议在 GitHub 上给 prod 环境加人工审批 |
| `main` 及其他 | 不部署 | 只跑检查 |

做法（`.github/workflows/ci.yml` 的 `deploy` 任务）：把这次提交的代码用 rsync 同步到服务器的部署目录（不碰 `.env*`、`backups/`、`certs/`），再执行 `make up env=<环境>`；后端启动时自动迁移。服务器不需要仓库访问权限。

一次性配置：

1. 服务器上为每个环境准备一个部署目录（例如 `~/boardgame-test`、`~/boardgame-prod`），放好对应的环境文件（第 3 节）；部署用户在 `docker` 组里，装好 `make`、`rsync`。
2. 生成一对部署专用的 SSH 密钥，公钥加到部署用户的 `~/.ssh/authorized_keys`。
3. GitHub 仓库 **Settings → Environments** 新建 `test`、`prod`，分别填：
   - 变量 `DEPLOY_HOST`（服务器地址）、`DEPLOY_USER`（部署用户）、`DEPLOY_DIR`（部署目录的绝对路径）；
   - 密钥 `DEPLOY_SSH_KEY`（私钥全文）、`DEPLOY_KNOWN_HOSTS`（`ssh-keyscan <服务器地址>` 的输出）。
4. 某个环境没填 `DEPLOY_HOST` 时，该环境的部署任务跳过，不算失败。prod 在正式适配器完成前起不来（第 7.4 节），在那之前不要给 prod 填部署目标。

### 6.2 本机开发接 test 环境

不想在本机跑后端和数据库时，可以只跑两个前端，接口转发到 test 环境：

1. `.env` 里设 `DEV_API_TARGET=http://<test 服务器>:<端口>`、`DEV_API_SITE_PASSWORD=<test 的站点密码>`（用户名不是 `boardgame` 时再设 `DEV_API_SITE_USER`）。
2. `make dev-remote`，打开 `http://localhost:10086/m/`、`http://localhost:5173/admin/`。

开发服务器转发 `/api` 时自动带上站点 Cookie，浏览器里不用再输站点密码。数据是 test 环境的：改动会影响别人的验收数据，前端改动要配合还没部署的后端改动时，仍用 `make dev` 在本机跑。

## 7. 正式环境前置条件

正式上线前**全部**完成：

### 7.1 资质与平台

- [ ] 营业主体、微信小程序（企业主体）和 AppID；境内服务器与 **ICP 备案**域名。
- [ ] 微信支付商户号，与小程序关联；APIv3 密钥、商户证书。
- [ ] 小程序后台：服务器域名（request 合法域名 `https://<正式域名>`）、业务域名、扫普通链接二维码打开小程序的规则（桌位 `/t/`、桌游盒 `/g/`、拼团 `/p/`），订阅消息模板。
- [ ] 隐私保护指引、用户协议（[privacy.md](../domain/privacy.md)）。

### 7.2 正式适配器

后端、小程序各平台能力的正式实现，见 [miniapp-migration.md](miniapp-migration.md) §3。没完成前对应的 `weapp` / `wechat` / `wecom` 实现会抛"未实现"。

### 7.3 初始数据

种子数据是**演示数据**（门店名、桌位、价格、会员产品都是虚构的），正式环境不导入。

- **第一位店长**：后端首次启动时自动建内置管理员 `admin`（店长角色）。上线后**立即**用它登录后台并改密码，再在 M-09 用邀请码把店长本人的微信绑定为店长，或"添加账号"给店长建一个账号密码账号；之后可以继续保留 `admin` 作为备用账号，或在 M-09 停用。
- 门店信息、桌型桌位、价格版本、会员产品、商品在后台录入。

### 7.4 启动检查

`APP_ENV=prod` 时后端在以下情况拒绝启动（测试：`backend/tests/core/test_config.py`，S11-AC-06）：

- `APP_SECRET` 为空或少于 32 个字符；
- `WECHAT_AUTH_ADAPTER` 是 `mock`，或者填了 `weapp` 但还没接入；
- `PAY_PROVIDER` 是 `mock`，或者填了 `wechat` 但还没接入；
- `WECHAT_APP_ID` 没填或还是 `mock-app`；
- `ADMIN_INITIAL_PASSWORD` 是默认的 `123456`、为空或少于 12 个字符（安全审查 H1：改密码接口不需要登录，用公开的初始密码就能抢先改掉 `admin` 的密码）；
- `APP_DB_PASSWORD` 为空或少于 16 个字符；连上数据库后再检查一次：应用用的账号是超级用户，或者能改审计日志（说明没有执行授权）时拒绝启动（[ADR 0011](../architecture/adr/0011-runtime-db-role.md)，测试：`backend/tests/core/test_runtime_role.py`）。

**微信登录和支付目前都没接入，所以 `prod` 现在不能启动**（用户 2026-12-30 决定接好再上线，[S46](../slices/S46/spec.md)）；接入后怎么放行见 [miniapp-migration.md](miniapp-migration.md) §3。这两项填了不认识的值时，任何环境都不能启动。

后台的"模拟扫码"在 `prod` 下也会被后端拒绝。

## 8. 卸载

```bash
make down env=<环境>
```

删除数据（**不可恢复**，先确认已有备份并拷出服务器）：

```bash
make compose env=<环境> args="down -v"
```

## 9. 从旧的单环境部署迁移

2026-12-09 之前的部署只有一个 `.env`，用 `COMPOSE_FILES` 叠加 `docker-compose.server.yml` 或 `docker-compose.http.yml`（这两个文件已删除）。原来那套改作 **dev 环境**，数据和备份原样沿用（项目名本来就是 `boardgame`，备份目录本来就是 `backups/`）：

1. 先备份：旧版本代码下执行 `make backup`。
2. 停旧环境：旧版本代码下执行 `make down`（不要删数据卷）。
3. 在 `.env` 里删掉 `COMPOSE_FILES`，加一行 `RESTART_POLICY=unless-stopped`；原来用 `docker-compose.server.yml`（HTTPS）的再加 `COMPOSE_EXTRA_FILES=infra/docker-compose.tls.yml`。
4. 更新代码后 `make up`，在 M-13 确认数据和备份都在。

test、prod 另建部署目录，按第 3、5 节新部署。

## 10. 启用受限数据库账号（2026-12-14 之前部署的环境）

[ADR 0011](../architecture/adr/0011-runtime-db-role.md) 之后，后端容器启动时依次执行：迁移（拥有者账号）→ `python -m app.dbtools grant-runtime`（建立或更新运行时账号并授权）→ 启动服务（只用运行时账号）。已有环境升级：

1. 先备份：`make backup env=<环境>`。
2. 在环境文件里加 `APP_DB_PASSWORD=<随机值>`（`APP_DB_USER` 默认 `boardgame_app`，一般不用写）；prod 再把 `ADMIN_INITIAL_PASSWORD` 改成至少 12 个字符的随机值（`admin` 已经改过密码的，这个值只在以后重置密码时用到）。
3. 更新代码后 `make up env=<环境>`，后端日志里应有"已授权运行时账号 boardgame_app；只追加的表 7 张"。
4. 在 M-13 确认环境、迁移版本正常，再做一笔线下收款试一下。

不设 `APP_DB_PASSWORD` 时（只允许 dev、test），应用继续用拥有者账号，授权一步会跳过。备份和恢复不再带权限信息（`--no-privileges`），恢复后后端重启时会重新授权。

