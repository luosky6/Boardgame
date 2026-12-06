#!/usr/bin/env bash
# 恢复演练（make restore-drill，S9c spec §5，AC-18）：
#   scripts/restore-drill.sh            先备份一次，用这份备份演练整条链路
#   scripts/restore-drill.sh <备份文件>  演练指定的备份（旧备份的迁移版本落后时会核验失败）
# 恢复到临时库 → app.dbtools verify 核验 → 删除临时库。不碰正在用的库。核验失败时退出码非 0。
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
DIR="${BACKUP_DIR:-$ROOT/backups}"
TARGET="${DB_NAME}_restore"
DOCKER="${DOCKER:-docker}"
COMPOSE="$DOCKER compose -f infra/docker-compose.yml --env-file .env"

latest="${1:-}"
if [ -z "$latest" ]; then
  ./scripts/backup.sh
  latest="$(ls -1t "$DIR"/"$DB_NAME"-*.dump | head -n 1)"
fi
echo "演练使用备份：$(basename "$latest")"

RESTORE_DB="$TARGET" ./scripts/restore.sh "$latest"

status=0
if [ -n "$($COMPOSE ps --status running -q backend 2>/dev/null)" ]; then
  # 完整环境：在后端容器里核验（容器内的 DATABASE_URL 指向 db 服务）
  $COMPOSE exec -T -e TARGET="$TARGET" backend sh -c \
    'python -m app.dbtools verify "${DATABASE_URL%/*}/$TARGET" "$DATABASE_URL"' || status=$?
else
  # 本机开发（make dev）：用本机的 uv 环境
  LIVE_URL="${DATABASE_URL:?需要 .env 里的 DATABASE_URL}"
  RESTORE_URL="${LIVE_URL%/*}/$TARGET"
  (cd backend && uv run python -m app.dbtools verify "$RESTORE_URL" "$LIVE_URL") || status=$?
fi

$COMPOSE exec -T db psql -U "$DB_USER" -d postgres -q -c "DROP DATABASE IF EXISTS \"$TARGET\" WITH (FORCE)"
if [ "$status" -ne 0 ]; then
  echo "恢复演练失败" >&2
  exit "$status"
fi
echo "恢复演练通过"
