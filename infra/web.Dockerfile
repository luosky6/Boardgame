# 前端镜像：构建小程序 H5 和后台，交给 Nginx 托管，并反向代理后端。构建上下文是仓库根目录。
FROM node:26-slim AS build
# 国内服务器构建（deployment.md §5.1）：NPM_REGISTRY 设为镜像站；不设则用官方源
ARG NPM_REGISTRY=
RUN if [ -n "$NPM_REGISTRY" ]; then echo "registry=$NPM_REGISTRY" > /root/.npmrc; fi && npm install -g pnpm@12.14.0
WORKDIR /repo
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY packages/ packages/
COPY apps/miniapp/package.json apps/miniapp/
COPY apps/admin-web/package.json apps/admin-web/
RUN pnpm install --frozen-lockfile
COPY apps/ apps/
RUN pnpm --filter miniapp build:h5 && pnpm --filter admin-web build

FROM nginx:1.29-alpine
COPY infra/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY infra/nginx/app-locations.conf /etc/nginx/snippets/app-locations.conf
# HTTPS 入口：服务器叠加文件把它挂成 conf.d/default.conf（S11）
COPY infra/nginx/tls.conf /etc/nginx/tls.conf
# 站点密码（S11 spec §9.2）：容器启动时按 SITE_USER / SITE_PASSWORD 生成；默认不启用
COPY infra/nginx/40-site-auth.sh /docker-entrypoint.d/40-site-auth.sh
RUN chmod 755 /docker-entrypoint.d/40-site-auth.sh && SITE_PASSWORD= /docker-entrypoint.d/40-site-auth.sh
COPY --from=build /repo/apps/miniapp/dist/h5 /usr/share/nginx/html/m
COPY --from=build /repo/apps/admin-web/dist /usr/share/nginx/html/admin
