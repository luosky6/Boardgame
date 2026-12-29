#!/bin/sh
# 导出数据库备份和核验清单（S43，DAT-06）。自动备份（backup-loop.sh）、手动备份（scripts/backup.sh）和恢复演练共用。
#   backup-db.sh dump <清单文件> >备份.dump   备份写到标准输出；清单和备份用同一个快照，备份期间的新数据不会造成差异
#   backup-db.sh manifest >清单              只输出这个库的清单（恢复之后核对用）
# 清单每张表一行：表名、行数、内容校验值、各金额列合计；只有表名和数字，没有个人资料。最后一行 #end 表示写完整。
# dump 的退出码只看备份本身；清单没写成时删掉清单，只提示。
# 连接参数来自 PGUSER / PGDATABASE 等环境变量。需要 PostgreSQL 16 以上的 psql。
set -eu

# 会话设置固定下来，两边把同一行转成文本的结果才一样
SETTINGS="SET TimeZone = 'UTC'; SET DateStyle = 'ISO, YMD'; SET IntervalStyle = 'postgres'; SET bytea_output = 'hex'; SET extra_float_digits = 1; SET search_path = pg_catalog;"

MANIFEST_SQL="
SELECT '#manifest 1';
SELECT format('%s.%s', s.nsp, s.rel), v[1], v[2], v[3]
FROM (
  SELECT n.nspname AS nsp, c.relname AS rel,
    (SELECT string_agg(format('%L || coalesce(sum(%I), 0)', a.attname || '=', a.attname), ' || '','' || ' ORDER BY a.attname)
     FROM pg_attribute a
     WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped AND a.attname LIKE '%\\_fen'
       AND a.atttypid IN ('int2'::regtype, 'int4'::regtype, 'int8'::regtype)) AS money
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE c.relkind = 'r' AND n.nspname <> 'information_schema' AND n.nspname NOT LIKE 'pg\\_%'
) s
CROSS JOIN LATERAL (
  SELECT xpath('/row/*/text()', query_to_xml(format(
    'SELECT count(*) AS n, coalesce(sum(hashtextextended((bk_row.*)::text, 0)::numeric), 0) AS h, %s AS m FROM %I.%I AS bk_row',
    coalesce(s.money, '''-'''), s.nsp, s.rel), false, true, ''))::text[] AS v
) x
ORDER BY s.nsp || '.' || s.rel COLLATE \"C\";
SELECT '#end';
"

case "${1:-}" in
  manifest)
    printf '%s\n' "$SETTINGS" "$MANIFEST_SQL" | psql -X -q -At -F '	' -v ON_ERROR_STOP=1
    ;;
  dump)
    manifest=$2
    done_flag=$(mktemp)
    rm -f "$manifest" "$done_flag"
    trap 'rm -f "$done_flag"' EXIT
    export DONE_FLAG="$done_flag"
    # 事务一直开着，pg_dump 用它的快照；psql 自己的输出都进清单，标准输出只有备份内容
    ok=0
    psql -X -q -At -F '	' -v ON_ERROR_STOP=1 -v manifest="$manifest" <<SQL || ok=$?
\\o /dev/null
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT pg_export_snapshot() AS snap \\gset
\\setenv SNAP :snap
\\! pg_dump --format=custom --no-owner --no-privileges --snapshot="\$SNAP" && : >"\$DONE_FLAG"
$SETTINGS
\\o :manifest
$MANIFEST_SQL
\\o
COMMIT;
SQL
    if [ ! -e "$done_flag" ]; then
      rm -f "$manifest"
      echo "数据库备份失败" >&2
      exit 1
    fi
    if [ "$ok" -ne 0 ] || [ "$(tail -n 1 "$manifest" 2>/dev/null)" != '#end' ]; then
      rm -f "$manifest"
      echo "核验清单没有生成，这份备份恢复后没法核对数据是否完整" >&2
    fi
    ;;
  *)
    echo "用法：backup-db.sh dump <清单文件> | manifest" >&2
    exit 2
    ;;
esac
