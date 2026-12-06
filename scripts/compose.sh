#!/usr/bin/env bash
# 公用：按 .env 里的 COMPOSE_FILES 拼出 docker compose 命令（S11），供 backup / restore / restore-drill 使用。
#   COMPOSE_FILES 默认只有 infra/docker-compose.yml；服务器上再加 infra/docker-compose.server.yml（以空格分隔）。
#   没有 docker 组权限时 DOCKER="sudo docker"。
# 用法：先加载 .env，再 . scripts/compose.sh，之后 $COMPOSE exec -T db ...
COMPOSE="${DOCKER:-docker} compose"
for _f in ${COMPOSE_FILES:-infra/docker-compose.yml}; do
  COMPOSE="$COMPOSE -f $_f"
done
COMPOSE="$COMPOSE --env-file .env"
unset _f
