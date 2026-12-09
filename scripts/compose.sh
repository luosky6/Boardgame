#!/usr/bin/env bash
# 公用：选环境、加载环境文件、拼出 docker compose 命令（ADR 0010），供 backup / restore / restore-drill 使用。
#   环境由 BG_ENV 指定：dev（默认，读 .env）/ test（读 .env.test）/ prod（读 .env.prod）。
#   经 make 调用时由 make env=<环境> 传入；直接运行脚本时写在前面：BG_ENV=prod scripts/restore.sh <文件>
#   与 Makefile 的规则保持一致：项目名、叠加文件、备份目录。
#   没有 docker 组权限时 DOCKER="sudo docker"。
# 用法：在仓库根目录 . scripts/compose.sh，之后 $COMPOSE exec -T db ...；备份目录在 $BACKUP_PATH。
BG_ENV="${BG_ENV:-${env:-dev}}"
case "$BG_ENV" in
  dev) ENV_FILE=.env ;;
  test | prod) ENV_FILE=".env.$BG_ENV" ;;
  *) echo "BG_ENV 只能是 dev、test、prod" >&2; exit 2 ;;
esac
if [ -f "$ENV_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  . "./$ENV_FILE"
  set +a
elif [ "$BG_ENV" != dev ]; then
  echo "缺少 $ENV_FILE" >&2; exit 2
fi
if [ -n "${COMPOSE_FILES:-}" ]; then
  echo "$ENV_FILE 里的 COMPOSE_FILES 已废弃：删掉它，改用 BG_ENV / make env=（见 docs/handover/deployment.md §3）" >&2; exit 2
fi
if [ "$BG_ENV" = dev ]; then
  COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-boardgame}"
  BACKUP_HOST_DIR="${BACKUP_HOST_DIR:-../backups}"
else
  COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-boardgame-$BG_ENV}"
  BACKUP_HOST_DIR="${BACKUP_HOST_DIR:-../backups/$BG_ENV}"
fi
case "$BACKUP_HOST_DIR" in
  /*) BACKUP_PATH="$BACKUP_HOST_DIR" ;;
  ../*) BACKUP_PATH="$PWD/${BACKUP_HOST_DIR#../}" ;;
  *) BACKUP_PATH="$PWD/infra/$BACKUP_HOST_DIR" ;;
esac
export BG_ENV COMPOSE_PROJECT_NAME BACKUP_HOST_DIR
_files="infra/docker-compose.yml infra/docker-compose.$BG_ENV.yml"
[ "$BG_ENV" = prod ] && _files="$_files infra/docker-compose.tls.yml"
_files="$_files ${COMPOSE_EXTRA_FILES:-}"
COMPOSE="${DOCKER:-docker} compose -p $COMPOSE_PROJECT_NAME"
for _f in $_files; do
  COMPOSE="$COMPOSE -f $_f"
done
COMPOSE="$COMPOSE --env-file $ENV_FILE"
unset _f _files
