#!/bin/sh
# 核对登记的文件在备份里都有、大小一致（S32、S43）：check-files.sh <.files 目录>，标准输入每行"大小 相对路径"。
set -eu
errors=0
while read -r size f; do
  [ -n "$f" ] || continue
  if [ ! -f "$1/$f" ]; then
    echo "核验失败：备份里缺少文件 $f" >&2
  elif [ "$(wc -c <"$1/$f")" -ne "$size" ]; then
    echo "核验失败：文件大小不对 $f（登记 $size 字节，备份里 $(($(wc -c <"$1/$f"))) 字节）" >&2
  else
    continue
  fi
  errors=$((errors + 1))
done
[ "$errors" -eq 0 ]
