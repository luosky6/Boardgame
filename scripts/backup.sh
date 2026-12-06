#!/usr/bin/env bash
# 备份数据库到 backups/（make backup）。S1-AC-12、AC-18（部分）。
# 使用 Compose 中 db 容器自带的 pg_dump，输出 custom 格式，可以用 pg_restore 恢复：
#   pg_restore --clean --if-exists -d <数据库连接> backups/<文件>.dump
# backups/ 已在 .gitignore 中，备份文件不得提交（含个人资料）。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

DB_USER="${POSTGRES_USER:-boardgame}"
DB_NAME="${POSTGRES_DB:-boardgame}"
OUT_DIR="${BACKUP_DIR:-$ROOT/backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="$OUT_DIR/${DB_NAME}-${STAMP}.dump"

mkdir -p "$OUT_DIR"
chmod 750 "$OUT_DIR"  # 属组可读：后端容器加入该组只读列出备份（S9c）

DOCKER="${DOCKER:-docker}"  # 没有 docker 组权限时可以 DOCKER="sudo docker"
TMP_FILE="$OUT_FILE.partial"
$DOCKER compose -f infra/docker-compose.yml --env-file .env exec -T db \
  pg_dump -U "$DB_USER" -d "$DB_NAME" --format=custom --no-owner >"$TMP_FILE"
mv "$TMP_FILE" "$OUT_FILE"
chmod 640 "$OUT_FILE"

# 校验：备份文件能被 pg_restore 读出目录
$DOCKER compose -f infra/docker-compose.yml --env-file .env exec -T db pg_restore --list <"$OUT_FILE" >/dev/null

echo "备份完成：$OUT_FILE"
