# 部署手册

> 状态：生效 · 更新：2026-12-08 · 关联需求：M4、M6、PLT-04、IAM-06 · SPEC：§2.2、§13.1 · 切片：[S11](../slices/S11/spec.md)

本手册说明怎样在一台 Linux 服务器上部署系统。先部署**验收环境**，按 [manual-tests.md](manual-tests.md) 验收；正式环境还要先完成第 7 节的前置条件。

## 1. 两种环境

| 环境 | `APP_ENV` | 平台能力 | 用途 | 访问控制 |
|---|---|---|---|---|
| 验收环境 | `dev` | 全部模拟实现（mock） | 演示、验收、培训 | **必须**设置站点密码 `SITE_PASSWORD`（第 3.3 节）：模拟登录可以直接选店长身份 |
| 正式环境 | `prod` | 登录、支付必须是正式实现，否则后端拒绝启动 | 营业 | 公网 HTTPS |

两种环境用同一套镜像和 Compose 文件，只有 `.env` 不同。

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

```bash
cp .env.example .env && chmod 600 .env
```

`.env` 不得提交到仓库，也不要发到聊天工具里。

### 3.1 配置项

| 配置项 | 验收环境 | 正式环境 | 说明 |
|---|---|---|---|
| `APP_ENV` | `dev` | `prod` | `prod` 会做启动检查（第 7.4 节） |
| `APP_SECRET` | 建议也设置 | **必须**，至少 32 个字符的随机值 | 加密手机号等敏感字段。**设置后不能随意更换**，否则已加密的手机号无法解密（见 [operations.md](operations.md) §7） |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | 改成随机密码 | 改成随机密码 | 数据库账号，只在第一次启动时生效（之后改要进数据库改） |
| `DATABASE_URL` / `TEST_DATABASE_URL` | 不用改 | 不用改 | 只给本机开发用；容器里的后端由 Compose 拼出连接串 |
| `LOG_LEVEL` | `INFO` | `INFO` | |
| `SCHEDULER_ENABLED` | `true` | `true` | 事件分发和定时任务在后端进程内运行，单实例保持 `true` |
| `WECHAT_APP_ID` | `mock-app` | 小程序 AppID | |
| `WECHAT_AUTH_ADAPTER` | `mock` | `weapp` | 正式实现由接手方完成（[miniapp-migration.md](miniapp-migration.md) §3） |
| `PAY_PROVIDER` | `mock` | `wechat` | 同上 |
| `PAY_TIMEOUT_MINUTES` | `5` | 按商户配置 | 线上支付多少分钟没回调就关闭 |
| `NOTIFY_PROVIDER` | `mock` | `weapp` | 订阅消息 |
| `GROUP_BOT_PROVIDER` / `GROUP_BOT_WEBHOOK` | `mock` / 空 | `wecom` / webhook 地址 | 店员群机器人；webhook 等同密钥 |
| `WEATHER_PROVIDER` | `none` | `none`，或接入的天气服务 | 天气适配器（S13d）：`none` 时天气在后台手工录入或导入；接真实服务要在 `backend/app/dat/adapters/weather.py` 加实现，密钥只放环境变量；`mock` 只用于开发演示 |
| `APP_SESSION_DAYS` / `ADMIN_SESSION_HOURS` | 默认 | 默认 | 小程序、后台登录有效期 |
| `PUBLIC_BASE_URL` | `https://<验收域名>` | `https://<正式域名>` | 桌位、桌游盒、订单码链接的前缀。**换域名后要重新发放标签** |
| `DEFAULT_STORE_CODE` | `S001` | `S001` | 单店固定 |
| `SITE_USER` / `SITE_PASSWORD` | `boardgame` / **必须设置** | 留空 | 站点密码（第 3.3 节）。不能含冒号 |
| `ADMIN_INITIAL_PASSWORD` | `123456` | `123456`（首次登录必须改） | 内置管理员 `admin` 的初始密码（第 5 节第 5 步）；忘记密码时重置回这个值 |
| `TARO_APP_ADAPTER` | `mock` | — | 只影响 H5 构建；正式小程序在本机构建时设为 `weapp` |
| `COMPOSE_FILES` | `"infra/docker-compose.yml infra/docker-compose.server.yml"` | 同左 | 叠加服务器配置（第 3.2 节） |
| `WEB_PORT` / `WEB_TLS_PORT` | `80` / `443` | `80` / `443` | Web 对外端口 |
| `TLS_CERT_DIR` | 证书目录 | 证书目录 | 内含 `fullchain.pem`、`privkey.pem`（第 4 节） |
| `BACKUP_INTERVAL_HOURS` / `BACKUP_KEEP` / `BACKUP_HOST_DIR` | 默认 | 按需 | 自动备份间隔、保留份数、目录（默认仓库下 `backups/`） |
| `BGG_TOKEN` | 空 | 空 | 只在开发时生成种子目录用 |

生成随机值：

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 3.2 服务器叠加配置做了什么

`infra/docker-compose.server.yml` 叠加在基础文件 `infra/docker-compose.yml` 上：

- 数据库不映射宿主机端口，只在 Compose 内网可达；
- 全部服务 `restart: unless-stopped`，服务器重启后自动拉起；
- Web 同时监听 80 和 443，80 只用于证书签发（`/.well-known/acme-challenge/`），其余跳转到 HTTPS；
- 挂载 `TLS_CERT_DIR` 到容器的 `/etc/nginx/certs`。

Nginx 的站点路由只写在 `infra/nginx/app-locations.conf` 一处；`default.conf`（只有 HTTP，本机 `make up` 用）和 `tls.conf`（HTTPS，服务器用）都引用它。

`make` 的各个命令和 `scripts/` 里的备份、恢复脚本都按 `.env` 里的 `COMPOSE_FILES` 调用 Compose，所以设置一次即可。

### 3.3 站点密码（验收环境）

`.env` 里设置 `SITE_PASSWORD`（用户名 `SITE_USER`，默认 `boardgame`）后，打开任何页面都要先输入站点密码，没有密码的人连登录页都看不到：

- 页面用浏览器自带的 HTTP Basic 认证弹窗；通过后页面下发一个 Cookie，接口靠这个 Cookie 放行（接口的 `Authorization` 头放的是登录令牌，不能再用 Basic）；
- `/health`、`/ready`（监控）、`/api/v1/txn/callbacks/`（支付回调）不需要站点密码；
- 密码文件在 Web 容器启动时生成，改密码后 `make up` 即可，所有人要重新输入；
- 正式环境**不要**设置，顾客要能直接打开。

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
docker compose -f infra/docker-compose.yml -f infra/docker-compose.server.yml --env-file .env exec web nginx -s reload
```

**只在内网验收、没有域名**：可以用自签证书（浏览器会提示不安全，小程序不能用）：

```bash
mkdir -p certs && openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=boardgame.local" -keyout certs/privkey.pem -out certs/fullchain.pem
```

## 5. 部署验收环境

1. 按第 3 节写好 `.env`：`APP_ENV=dev`，全部适配器 `mock`，`SITE_PASSWORD`，`COMPOSE_FILES`、`TLS_CERT_DIR`、`WEB_PORT=80`、`WEB_TLS_PORT=443`、`PUBLIC_BASE_URL=https://<域名>`。
2. 启动（第一次构建需要几分钟）：

   ```bash
   make up
   ```

3. 导入种子数据（演示门店、桌位、桌游目录、演示账号、虚构价格；可以重复执行）：

   ```bash
   make seed-up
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
   docker compose -f infra/docker-compose.yml -f infra/docker-compose.server.yml --env-file .env exec backend python -m app.dbtools reset-admin-password
   ```

7. 在后台 **系统状态（M-13）** 确认：环境 `dev`、各适配器是 `mock`、调度器运行中、最近有备份。
8. 跑冒烟测试（在服务器或任一装了 Node.js 的电脑上，代码同一版本）：

   ```bash
   pnpm install --frozen-lockfile --filter @boardgame/smoke && pnpm --filter @boardgame/smoke install-browser
   ```

   ```bash
   SMOKE_BASE_URL=https://<域名> make smoke
   ```

   自签证书再加 `SMOKE_IGNORE_HTTPS_ERRORS=1`；`.env` 里的站点密码会自动带上（在别的电脑上跑时设 `SMOKE_SITE_PASSWORD`）。冒烟会创建测试数据（开台、结账等），**不要对正式环境跑**。

9. 恢复演练（不碰正在用的库）：

   ```bash
   make restore-drill
   ```

10. 按 [manual-tests.md](manual-tests.md) 逐条手工验收。

### 5.1 没有域名：只用 IP + 端口（验收环境）

服务器没有域名、或 80/443 已被别的站点占用时，用无证书叠加文件 `infra/docker-compose.http.yml`（只有 HTTP，其余同 `docker-compose.server.yml`）：

- `.env` 里设 `COMPOSE_FILES="infra/docker-compose.yml infra/docker-compose.http.yml"`、`WEB_PORT=<对外端口>`、`PUBLIC_BASE_URL=http://<IP>:<端口>`，**必须**设 `SITE_PASSWORD`；不需要 `TLS_CERT_DIR`；
- 云服务器的防火墙或安全组放行这个端口；
- 站点密码和登录令牌是明文 HTTP 传输，只能用于演示验收，不能用于正式环境。

**国内服务器构建镜像**：服务器访问 GitHub、ghcr.io、PyPI、npm 官方源往往很慢或失败。`.env` 里加下面几项，构建时改走国内镜像站（不设则用官方源；Python 包仍按 `uv.lock` 的哈希校验）：

| 配置项 | 示例（腾讯云） | 说明 |
|---|---|---|
| `UV_IMAGE` | 能拉到的同版本 uv 镜像 | 默认 `ghcr.io/astral-sh/uv:0.13.10` |
| `PYPI_FILES_MIRROR` | `https://mirrors.cloud.tencent.com/pypi/` | 替换 `uv.lock` 里的 `https://files.pythonhosted.org/` |
| `NPM_REGISTRY` | `https://mirrors.cloud.tencent.com/npm/` | 前端依赖源 |

Docker Hub 基础镜像用 Docker 守护进程的镜像加速（腾讯云：`/etc/docker/daemon.json` 写 `{"registry-mirrors": ["https://mirror.ccs.tencentyun.com"]}` 后重启 Docker）。内存不足 4 GB 时构建前端可能很慢，确认有交换分区。

## 6. 升级

```bash
git pull && make up
```

- 后端容器启动时自动执行数据库迁移（`alembic upgrade head`），迁移失败时后端起不来，旧数据不变。
- 升级前先手工备份一次：`make backup`。
- 回滚：`git checkout <旧版本> && make up` 只回滚代码；**迁移不自动降级**。新版本带了迁移时，回滚要用升级前的备份恢复（[operations.md](operations.md) §4）。
- 版本变化见 [CHANGELOG.md](../../CHANGELOG.md)。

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
- `WECHAT_AUTH_ADAPTER=mock`；
- `PAY_PROVIDER=mock`。

后台的"模拟扫码"在 `prod` 下也会被后端拒绝。内置管理员的默认密码不在启动检查里：它只能用来进入改密码步骤。

## 8. 卸载

```bash
make down
```

删除数据（**不可恢复**，先确认已有备份并拷出服务器）：

```bash
docker compose -f infra/docker-compose.yml -f infra/docker-compose.server.yml --env-file .env down -v
```
