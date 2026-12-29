#!/bin/sh
# 比较两份核验清单（S43）：compare-manifest.sh <备份时的清单> <恢复后的清单>。有差异时逐条写明，退出码 1。
set -eu
for f in "$1" "$2"; do
  if [ "$(head -n 1 "$f")" != '#manifest 1' ] || [ "$(tail -n 1 "$f")" != '#end' ]; then
    echo "核验清单不完整：$(basename "$f")" >&2
    exit 1
  fi
done
awk -F '\t' '
  function bad(msg) { print "核验失败：" msg > "/dev/stderr"; errors++; return 1 }
  /^#/ { next }
  NR == FNR { n[$1] = $2; h[$1] = $3; m[$1] = $4; tables++; rows += $2; next }
  !($1 in n) { bad("多出表 " $1 "（备份时没有）"); next }
  {
    seen[$1] = 1
    same = 1
    if ($2 != n[$1]) { bad($1 "：备份时 " n[$1] " 行，恢复后 " $2 " 行"); same = 0 }
    if ($4 != m[$1]) {
      c = split(m[$1], a, ","); split($4, b, ",")
      found = 0
      for (i = 1; i <= c; i++) if (a[i] != b[i]) found = bad($1 " 金额合计（分）：备份时 " a[i] "，恢复后 " b[i])
      if (!found) bad($1 "：金额列和备份时不一样")
      same = 0
    }
    # 校验值超过浮点精度，按文字比较
    if (same && $3 "" != h[$1] "") bad($1 "：行数相同，但内容和备份时不一样")
  }
  END {
    for (t in n) if (!(t in seen)) bad("缺少表 " t "（备份时 " n[t] " 行）")
    if (tables == 0) bad("清单里没有任何表")
    if (errors) exit 1
    print "数据核对一致：" tables " 张表，" rows " 行，金额合计相同"
  }
' "$1" "$2"
