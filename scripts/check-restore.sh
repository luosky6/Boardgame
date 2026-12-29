#!/usr/bin/env bash
# 恢复核验自检（make check-restore，S43）：在 db 容器的临时库里做出各种坏的恢复结果，确认都能查出来。
# 数据来自正在用的库的一份备份（只读），只建和删自己的 <库名>_chk_* 临时库。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# shellcheck source=scripts/compose.sh
. "$ROOT/scripts/compose.sh"
DB_USER="${POSTGRES_USER:-boardgame}"
SRC="${POSTGRES_DB:-boardgame}_chk_src"
DST="${POSTGRES_DB:-boardgame}_chk_dst"
TMP="$(mktemp -d)"
REMOTE="/tmp/check-restore-$$.manifest"

db() { $COMPOSE exec -T -e PGUSER="$DB_USER" -e PGDATABASE="$1" db "${@:2}"; }
sql() { db "$1" psql -X -q -At -v ON_ERROR_STOP=1 -c "$2" </dev/null; }
drop() { db postgres psql -X -q -v ON_ERROR_STOP=1 -c "SET client_min_messages = warning" -c "DROP DATABASE IF EXISTS \"$1\" WITH (FORCE)" </dev/null; }
cleanup() {
  local code=$?
  # 库里是真实数据的副本：某一步失败也要继续删其余的
  drop "$SRC" || code=1
  drop "$DST" || code=1
  db postgres rm -f "$REMOTE" </dev/null || code=1
  rm -rf "$TMP" || code=1
  exit "$code"
}
trap cleanup EXIT

restore() { # restore <备份文件> <库> [pg_restore 参数]
  drop "$2"
  sql postgres "CREATE DATABASE \"$2\" TEMPLATE template0"
  db "$2" pg_restore -d "$2" --no-owner --no-privileges "${@:3}" <"$1"
}
check() { # check <说明> <期望的提示，空表示应当通过>
  db "$DST" sh -s manifest <infra/backup/backup-db.sh >"$TMP/dst.manifest"
  if sh infra/backup/compare-manifest.sh "$TMP/src.manifest" "$TMP/dst.manifest" >"$TMP/out" 2>&1; then code=0; else code=1; fi
  if { [ -z "$2" ] && [ "$code" -eq 0 ]; } || { [ -n "$2" ] && [ "$code" -eq 1 ] && grep -qF "$2" "$TMP/out"; }; then
    echo "✔ $1"
  else
    echo "✖ $1（退出码 $code，应当提示：${2:-通过}）" >&2
    head -n 5 "$TMP/out" >&2
    exit 1
  fi
}

db "${POSTGRES_DB:-boardgame}" pg_dump -Fc --no-owner --no-privileges </dev/null >"$TMP/live.dump"
restore "$TMP/live.dump" "$SRC"
# 固定的两行数据，不依赖库里原来有什么；big 表让导出多花点时间，好在中途写入
sql "$SRC" "CREATE SCHEMA chk; CREATE TABLE chk.pay (id int PRIMARY KEY, amount_fen int NOT NULL, note text);
  INSERT INTO chk.pay VALUES (1, 100, 'a'), (2, 200, 'b');
  CREATE TABLE chk.big AS SELECT i, repeat(md5(i::text), 20) AS t FROM generate_series(1, 200000) i;"

# 备份期间一直有新数据写入
: >"$TMP/writing"
(while [ -e "$TMP/writing" ]; do sql "$SRC" "INSERT INTO chk.pay SELECT max(id) + 1, 7, 'new' FROM chk.pay" || break; done) &
writer=$!
sleep 1
db "$SRC" sh -s dump "$REMOTE" <infra/backup/backup-db.sh >"$TMP/src.dump"
rm "$TMP/writing"
wait "$writer"
db postgres cat "$REMOTE" </dev/null >"$TMP/src.manifest"
backed="$(awk -F '\t' '$1 == "chk.pay" { print $2 }' "$TMP/src.manifest")"
now="$(sql "$SRC" 'SELECT count(*) FROM chk.pay')"
[ "$now" -gt "$backed" ] || { echo "✖ 备份期间没有写入新数据，用例无效" >&2; exit 1; }

restore "$TMP/src.dump" "$DST"
check "正常备份通过（备份时 $backed 行，备份期间和之后又写到 $now 行）" ""
sql "$DST" "UPDATE chk.pay SET note = 'x' WHERE id = 1"
check "改了一行内容" "chk.pay：行数相同，但内容和备份时不一样"
sql "$DST" "UPDATE chk.pay SET note = 'a', amount_fen = 101 WHERE id = 1"
check "改了一个金额" "chk.pay 金额合计（分）：备份时 amount_fen="
sql "$DST" "DELETE FROM chk.pay WHERE id = 1"
check "少一行" "chk.pay：备份时 $backed 行，恢复后 $((backed - 1)) 行"
sql "$DST" "DROP TABLE chk.pay"
check "缺一张表" "缺少表 chk.pay（备份时 $backed 行）"
restore "$TMP/src.dump" "$DST" --schema-only
check "只恢复了表结构" "chk.pay：备份时 $backed 行，恢复后 0 行"
echo "恢复核验自检通过"
