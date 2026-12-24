"""备份列表（DAT-06，S9c spec §5）：只读后端挂载的备份目录，列出 .dump 文件。"""

from datetime import UTC, datetime
from pathlib import Path

from app.core.config import get_settings
from app.dat.schemas import BackupFile

MAX_LIST = 50


def backup_dir() -> Path | None:
    raw = get_settings().backup_dir
    return Path(raw) if raw else None


def latest_complete() -> datetime | None:
    """最近一份完整备份的时间：.dump 旁边要有同名的 .files/（上传的文件，S32）。"""
    d = backup_dir()
    for f in list_backups():
        if d is not None and (d / f"{f.name.removesuffix('.dump')}.files").is_dir():
            return f.modified_at
    return None


def list_backups() -> list[BackupFile]:
    """时间倒序；正在写的 .partial 不算。目录不存在时返回空。"""
    d = backup_dir()
    if d is None:
        return []
    try:
        paths = list(d.glob("*.dump")) if d.is_dir() else []
    except OSError:  # 没有读权限：当作没有备份，由质量扫描报 BACKUP_STALE
        return []
    files = []
    for p in paths:
        try:
            st = p.stat()
        except OSError:
            continue
        files.append(
            BackupFile(
                name=p.name,
                size=st.st_size,
                modified_at=datetime.fromtimestamp(st.st_mtime, UTC),
            )
        )
    files.sort(key=lambda f: f.modified_at, reverse=True)
    return files[:MAX_LIST]
