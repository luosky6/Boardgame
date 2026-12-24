#!/bin/sh
# 备份上传的文件（S32 §5，DAT-06）：把 agt-files 卷复制到 /backups/<名字>.files/，和同名的 .dump 是一套。
# 自动备份（backup-loop.sh）和手动备份（scripts/backup.sh）共用，都在 backup 容器里运行。
# 和上一份内容相同的文件用硬链接，不重复占空间；先写 .partial，全部成功才改名。
# 用法：backup-files.sh <库名>-<时间>
set -eu
umask 027
SRC=${FILES_SRC:-/agt-files}
DIR=${BACKUPS:-/backups}
name=$1
out="$DIR/$name.files"
tmp="$out.partial"
list=$(mktemp)
trap 'rm -rf "$tmp" "$list"' EXIT
trap 'exit 1' INT TERM

prev=$(find "$DIR" -maxdepth 1 -type d -name "${name%-*}-*.files" | sort | tail -n 1)
rm -rf "$tmp"
mkdir "$tmp"
# .part 是正在上传的临时文件
(cd "$SRC" && find . -type f ! -name '*.part') >"$list"
while IFS= read -r f; do
  mkdir -p "$tmp/$(dirname "$f")"
  if [ -n "$prev" ] && cmp -s "$SRC/$f" "$prev/$f" && ln "$prev/$f" "$tmp/$f" 2>/dev/null; then
    continue
  fi
  # 复制途中被用户删掉的文件跳过，其他错误照常失败
  cp "$SRC/$f" "$tmp/$f" || [ ! -e "$SRC/$f" ]
done <"$list"
mv "$tmp" "$out"
echo "文件备份完成：$name.files（$(wc -l <"$list") 个文件）"
