#!/usr/bin/env bash
# 从备份恢复数据库（S9c spec §5，DAT-06、AC-18）。
#
#   scripts/restore.sh <备份文件>               恢复到临时库 <库名>_restore（先删再建），不碰正在用的库
#   scripts/restore.sh <备份文件> --into-live   覆盖正在用的库：先输入库名确认，自动先做一次备份，
#                                               停后端 → pg_restore --clean → 放回同名 .files/ 里的上传文件 → 启后端
#
# 环境默认 dev；服务器上写在前面：BG_ENV=prod scripts/restore.sh <文件> --into-live（ADR 0010）
# 用 Compose 里 db 容器自带的 pg_restore；没有 docker 组权限时 DOCKER="sudo docker"。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# 选环境（BG_ENV）、加载环境文件、拼出 $COMPOSE
# shellcheck source=scripts/compose.sh
. "$ROOT/scripts/compose.sh"

FILE="${1:-}"
MODE="${2:-}"
if [ -z "$FILE" ] || [ ! -f "$FILE" ]; then
  echo "用法：scripts/restore.sh <备份文件> [--into-live]" >&2
  exit 2
fi

DB_USER="${POSTGRES_USER:-boardgame}"
DB_NAME="${POSTGRES_DB:-boardgame}"
psql_db() { $COMPOSE exec -T db psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d postgres -q -c "$1"; }

# 先确认文件是有效的备份
$COMPOSE exec -T db pg_restore --list <"$FILE" >/dev/null

if [ "$MODE" = "--into-live" ]; then
  echo "将用 $(basename "$FILE") 覆盖正在使用的库 $DB_NAME，当前数据会被替换。"
  read -r -p "确认请输入库名 $DB_NAME：" answer
  if [ "$answer" != "$DB_NAME" ]; then
    echo "已取消" >&2
    exit 1
  fi
  # 数据库没备份成就停；只有文件没备份成（退出码 3）时继续，不然文件卷坏了反而没法恢复
  ./scripts/backup.sh || [ $? -eq 3 ]
  $COMPOSE stop backend
  $COMPOSE exec -T db pg_restore -U "$DB_USER" -d "$DB_NAME" --clean --if-exists --no-owner --no-privileges --single-transaction <"$FILE"
  # 上传的文件（S32）：只补充和覆盖，不删除卷里多出的文件。权限放开到可读，备份容器才读得到
  FILES="${FILE%.dump}.files"
  status=0
  if [ -d "$FILES" ]; then
    if tar --mode='u=rwX,go=rX' -C "$FILES" -cf - . |
      $COMPOSE run --rm --no-deps -T backend tar --no-overwrite-dir -xf - -C /data/agt-files; then
      echo "已放回上传的文件"
    else
      status=1
      echo "数据库已恢复，但上传的文件没有放回。解决上面的错误后重新执行同一条命令" >&2
    fi
  else
    echo "注意：这份备份没有上传的文件（$(basename "$FILES")），只恢复了数据库" >&2
  fi
  $COMPOSE start backend
  echo "已恢复到 $DB_NAME"
  exit "$status"
fi
if [ -n "$MODE" ]; then
  echo "未知参数：$MODE" >&2
  exit 2
fi

TARGET="${RESTORE_DB:-${DB_NAME}_restore}"
if [ "$TARGET" = "$DB_NAME" ]; then
  echo "临时库不能和正在用的库同名" >&2
  exit 2
fi
psql_db "DROP DATABASE IF EXISTS \"$TARGET\" WITH (FORCE)"
psql_db "CREATE DATABASE \"$TARGET\" OWNER \"$DB_USER\""
$COMPOSE exec -T db pg_restore -U "$DB_USER" -d "$TARGET" --no-owner --no-privileges --single-transaction <"$FILE"
echo "已恢复到临时库 $TARGET"
