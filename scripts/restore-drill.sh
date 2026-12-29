#!/usr/bin/env bash
# 恢复演练（make restore-drill，S9c spec §5，AC-18）：
#   scripts/restore-drill.sh            先备份一次，用这份备份演练整条链路
#   scripts/restore-drill.sh <备份文件>  演练指定的备份（旧备份的迁移版本落后时会核验失败）
# 恢复到临时库 → 核对迁移版本和表、备份时的清单（S43）、登记的文件 → 删除临时库。不碰正在用的库。
# 退出码：0 通过；4 旧备份没有清单，没法核对数据是否完整；其他非 0 是核验失败。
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
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"; drop_target' EXIT

RESTORE_DB="$TARGET" ./scripts/restore.sh "$latest"

status=0
if [ -n "$($COMPOSE ps --status running -q backend 2>/dev/null)" ]; then
  # 完整环境：在后端容器里核验（容器内的 DATABASE_URL 指向 db 服务）
  $COMPOSE exec -T -e TARGET="$TARGET" backend sh -c \
    'python -m app.dbtools verify "${DATABASE_URL%/*}/$TARGET"' </dev/null || status=1
else
  # 本机开发（make dev）：用本机的 uv 环境
  LIVE_URL="${DATABASE_URL:?需要 .env 里的 DATABASE_URL}"
  (cd backend && uv run python -m app.dbtools verify "${LIVE_URL%/*}/$TARGET") || status=1
fi

# 按备份时的清单逐表核对（S43）。不和正在用的库比：备份之后的新数据是正常的
MANIFEST="${latest%.dump}.manifest"
no_manifest=0
if [ -f "$MANIFEST" ]; then
  $COMPOSE exec -T -e PGUSER="$DB_USER" -e PGDATABASE="$TARGET" db sh -s manifest \
    <infra/backup/backup-db.sh >"$TMP/restored.manifest" || status=1
  sh infra/backup/compare-manifest.sh "$MANIFEST" "$TMP/restored.manifest" || status=1
else
  no_manifest=1
fi

# 数据库里登记的文件在备份里都要有，大小一致（S32、S43）
FILES="${latest%.dump}.files"
if [ -d "$FILES" ]; then
  $COMPOSE exec -T db psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$TARGET" -At -F ' ' -c \
    "SELECT size, store_id || '/' || path FROM agt.agt_file
     UNION ALL SELECT size, store_id || '/rules/' || id FROM rul.rule_source WHERE size IS NOT NULL" \
    </dev/null >"$TMP/registered" || status=1
  sh infra/backup/check-files.sh "$FILES" <"$TMP/registered" || status=1
else
  echo "这份备份没有上传的文件（$(basename "$FILES")）" >&2
  status=1
fi

if [ "$status" -ne 0 ]; then
  echo "恢复演练失败" >&2
  exit "$status"
fi
if [ "$no_manifest" -eq 1 ]; then
  echo "这份备份没有核验清单（$(basename "$MANIFEST")，S43 之前的备份都没有）：只核对了迁移版本、表是否齐全和登记的文件，不能证明数据完整" >&2
  exit 4
fi
echo "恢复演练通过"
