#!/bin/sh
# 自动备份（S9c spec §5，DAT-06）：每 BACKUP_INTERVAL_HOURS 小时 pg_dump 一次，保留最新 BACKUP_KEEP 份。
# 同时把上传的文件备份到同名的 .files/（S32，backup-files.sh）；文件备份失败时保留数据库备份，后台会报没有完整备份。
# 旁边的 .manifest 是恢复后核对用的清单（S43，backup-db.sh）。
# 先写 .partial，用 pg_restore --list 校验后再改名；失败的删除，下一个周期再试。
# 连接参数来自环境变量 PGHOST / PGUSER / PGPASSWORD / PGDATABASE（见 docker-compose.yml）。
set -u
INTERVAL=$(( ${BACKUP_INTERVAL_HOURS:-24} * 3600 ))
KEEP=${BACKUP_KEEP:-14}
DIR=${BACKUPS:-/backups}
# 作为 1 号进程要自己响应停止信号，不然要等到被强制结束
nap=
trap '[ -z "$nap" ] || kill "$nap"; exit 0' TERM INT
umask 027
chmod 750 "$DIR" 2>/dev/null || true

# 导出数据库和清单。代码更新后容器没重建时还没有挂上 backup-db.sh：照旧只备份数据库，不能停掉备份
dump_db() {
  if [ -f "$(dirname "$0")/backup-db.sh" ]; then
    sh "$(dirname "$0")/backup-db.sh" dump "$1.manifest.partial" >"$1.partial"
  else
    echo "没有 backup-db.sh，这份备份没有核验清单，请重建 backup 容器（make up）" >&2
    pg_dump --format=custom --no-owner --no-privileges -f "$1.partial"
  fi
}

while true; do
  # 中途被强制结束留下的半份；正在写的不会超过几小时
  find "$DIR" -maxdepth 1 -name "${PGDATABASE}-*.partial" -mmin +360 -exec rm -rf {} +
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  out="$DIR/${PGDATABASE}-${stamp}.dump"
  if dump_db "$out" && pg_restore --list "$out.partial" >/dev/null && sync "$out.partial"; then
    # 核验清单（S43）：没生成时脚本已经提示，备份照样保留
    [ ! -f "$out.manifest.partial" ] || mv "$out.manifest.partial" "${out%.dump}.manifest"
    mv "$out.partial" "$out"
    echo "备份完成：$(basename "$out")"
    sh "$(dirname "$0")/backup-files.sh" "$(basename "$out" .dump)" || echo "文件备份失败，只有数据库备份：$(basename "$out")" >&2
    # 只清理本库的备份，按修改时间保留最新 KEEP 份
    # 文件备份一直失败时，最新一份完整的（带 .files）不能删
    complete=$(ls -1dt "$DIR/${PGDATABASE}-"*.files 2>/dev/null | head -n 1)
    ls -1t "$DIR/${PGDATABASE}-"*.dump 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r f; do
      [ "${f%.dump}.files" != "$complete" ] || continue
      rm -rf "$f" "${f%.dump}.files" "${f%.dump}.manifest" && echo "清理旧备份：$(basename "$f")"
    done
  else
    rm -f "$out.partial" "$out.manifest.partial"
    echo "备份失败，下个周期重试" >&2
  fi
  sleep "$INTERVAL" &
  nap=$!
  wait "$nap"
done
