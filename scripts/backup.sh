#!/usr/bin/env bash
# 备份数据库和上传的文件到当前环境的备份目录（make backup [env=test|prod]；dev 是 backups/）。S1-AC-12、AC-18（部分）。
# 使用 Compose 中 db 容器自带的 pg_dump，输出 custom 格式，可以用 pg_restore 恢复：
#   pg_restore --clean --if-exists -d <数据库连接> backups/<文件>.dump
# backups/ 已在 .gitignore 中，备份文件不得提交（含个人资料）。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# 选环境（BG_ENV）、加载环境文件、拼出 $COMPOSE
# shellcheck source=scripts/compose.sh
. "$ROOT/scripts/compose.sh"

DB_USER="${POSTGRES_USER:-boardgame}"
DB_NAME="${POSTGRES_DB:-boardgame}"
OUT_DIR="${BACKUP_DIR:-$BACKUP_PATH}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="$OUT_DIR/${DB_NAME}-${STAMP}.dump"

mkdir -p "$OUT_DIR"
chmod 750 "$OUT_DIR"  # 属组可读：后端容器加入该组只读列出备份（S9c）

# 清单（S43）和备份用同一个快照，先写在容器的 /tmp，再取出来；没生成时脚本已经提示，备份照样保留
TMP_FILE="$OUT_FILE.partial"
MANIFEST="${OUT_FILE%.dump}.manifest"
REMOTE="/tmp/${DB_NAME}-${STAMP}-$$.manifest"
$COMPOSE exec -T -e PGUSER="$DB_USER" -e PGDATABASE="$DB_NAME" db sh -s dump "$REMOTE" \
  <infra/backup/backup-db.sh >"$TMP_FILE"
sync "$TMP_FILE"
mv "$TMP_FILE" "$OUT_FILE"
chmod 640 "$OUT_FILE"
if $COMPOSE exec -T db sh -c 'test -f "$1" && cat "$1" && rm -f "$1"' sh "$REMOTE" </dev/null >"$MANIFEST.partial"; then
  mv "$MANIFEST.partial" "$MANIFEST"
  chmod 640 "$MANIFEST"
else
  rm -f "$MANIFEST.partial"
fi

# 校验：备份文件能被 pg_restore 读出目录
$COMPOSE exec -T db pg_restore --list <"$OUT_FILE" >/dev/null

echo "备份完成：$OUT_FILE"

# 上传的文件（agt-files 卷）备份到同名的 .files/（S32）。make dev 直接跑后端时文件在 backend/var/，不在卷里。
# 只有这一步失败时退出码是 3，restore.sh 据此继续
BACKUP_UID="${BACKUP_UID:-$(id -u)}" BACKUP_GID="${BACKUP_GID:-$(id -g)}" \
  $COMPOSE run --rm --no-deps -T -v "$OUT_DIR:/backups" --entrypoint sh backup \
  /backup-files.sh "$(basename "$OUT_FILE" .dump)" </dev/null || {
  echo "文件备份失败，只有数据库备份：$OUT_FILE" >&2
  exit 3
}
