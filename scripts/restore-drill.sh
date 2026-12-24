#!/usr/bin/env bash
# 恢复演练（make restore-drill，S9c spec §5，AC-18）：
#   scripts/restore-drill.sh            先备份一次，用这份备份演练整条链路
#   scripts/restore-drill.sh <备份文件>  演练指定的备份（旧备份的迁移版本落后时会核验失败）
# 恢复到临时库 → app.dbtools verify 核验 → 删除临时库。不碰正在用的库。核验失败时退出码非 0。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# 选环境（BG_ENV）、加载环境文件、拼出 $COMPOSE
# shellcheck source=scripts/compose.sh
. "$ROOT/scripts/compose.sh"

DB_USER="${POSTGRES_USER:-boardgame}"
DB_NAME="${POSTGRES_DB:-boardgame}"
DIR="${BACKUP_DIR:-$BACKUP_PATH}"
TARGET="${DB_NAME}_restore"

latest="${1:-}"
if [ -z "$latest" ]; then
  ./scripts/backup.sh
  latest="$(ls -1t "$DIR"/"$DB_NAME"-*.dump | head -n 1)"
fi
echo "演练使用备份：$(basename "$latest")"

# 中途出错也要删掉临时库（里面有个人资料）
drop_target() { $COMPOSE exec -T db psql -U "$DB_USER" -d postgres -q -c "DROP DATABASE IF EXISTS \"$TARGET\" WITH (FORCE)"; }
trap drop_target EXIT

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

# 数据库里登记的文件在备份里都要有（S32）
FILES="${latest%.dump}.files"
if [ -d "$FILES" ]; then
  missing=0
  registered="$($COMPOSE exec -T db psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$TARGET" -At -c \
    "SELECT store_id || '/' || path FROM agt.agt_file
     UNION ALL SELECT store_id || '/rules/' || id FROM rul.rule_source WHERE size IS NOT NULL")"
  while IFS= read -r f; do
    [ -z "$f" ] || [ -f "$FILES/$f" ] || { missing=$((missing + 1)); echo "备份里缺少文件：$f" >&2; }
  done <<<"$registered"
  [ "$missing" -eq 0 ] || status=1
else
  echo "这份备份没有上传的文件（$(basename "$FILES")）" >&2
  status=1
fi

if [ "$status" -ne 0 ]; then
  echo "恢复演练失败" >&2
  exit "$status"
fi
echo "恢复演练通过"
