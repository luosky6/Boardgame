#!/bin/sh
# 自动备份（S9c spec §5，DAT-06）：每 BACKUP_INTERVAL_HOURS 小时 pg_dump 一次，保留最新 BACKUP_KEEP 份。
# 先写 .partial，用 pg_restore --list 校验后再改名；失败的删除，下一个周期再试。
# 连接参数来自环境变量 PGHOST / PGUSER / PGPASSWORD / PGDATABASE（见 docker-compose.yml）。
set -u
INTERVAL=$(( ${BACKUP_INTERVAL_HOURS:-24} * 3600 ))
KEEP=${BACKUP_KEEP:-14}
DIR=/backups
umask 027
chmod 750 "$DIR" 2>/dev/null || true

while true; do
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  out="$DIR/${PGDATABASE}-${stamp}.dump"
  if pg_dump --format=custom --no-owner --no-privileges -f "$out.partial" && pg_restore --list "$out.partial" >/dev/null; then
    mv "$out.partial" "$out"
    echo "备份完成：$(basename "$out")"
    # 只清理本库的备份，按修改时间保留最新 KEEP 份
    ls -1t "$DIR/${PGDATABASE}-"*.dump 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r f; do
      rm -f "$f" && echo "清理旧备份：$(basename "$f")"
    done
  else
    rm -f "$out.partial"
    echo "备份失败，下个周期重试" >&2
  fi
  sleep "$INTERVAL"
done
