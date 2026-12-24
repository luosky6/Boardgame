"""S32-AC-08：备份脚本。用假的 pg_dump 在临时目录里跑真实脚本，不需要容器。"""

import os
import subprocess
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[3] / "infra/backup"


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    for d in ("bin", "src/s/rules", "out"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "src/s/a b").write_text("A")
    (tmp_path / "src/s/rules/r").write_text("R")
    (tmp_path / "src/s/x.part").write_text("P")
    dump = tmp_path / "bin/pg_dump"
    dump.write_text('#!/bin/sh\nfor a; do f=$a; done\necho x >"$f"\n')
    (tmp_path / "bin/pg_restore").write_text("#!/bin/sh\nexit 0\n")
    for f in (tmp_path / "bin").iterdir():
        f.chmod(0o755)
    return {
        **os.environ,
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "FILES_SRC": str(tmp_path / "src"),
        "BACKUPS": str(tmp_path / "out"),
        "PGDATABASE": "bg",
        "BACKUP_KEEP": "2",
    }


def _files(env: dict[str, str], name: str) -> int:
    cmd = ["sh", str(SCRIPTS / "backup-files.sh"), name]
    return subprocess.run(cmd, env=env, capture_output=True, timeout=30).returncode


def test_unchanged_files_share_space(env: dict[str, str], tmp_path: Path) -> None:
    assert _files(env, "bg-1") == 0
    (tmp_path / "src/s/a b").write_text("A2")
    assert _files(env, "bg-2") == 0
    one, two = tmp_path / "out/bg-1.files/s", tmp_path / "out/bg-2.files/s"
    assert (one / "a b").read_text() == "A" and (two / "a b").read_text() == "A2"
    assert (one / "rules/r").samefile(two / "rules/r")
    assert not (two / "x.part").exists()


def test_failure_leaves_nothing(env: dict[str, str], tmp_path: Path) -> None:
    env["FILES_SRC"] = str(tmp_path / "missing")
    assert _files(env, "bg-1") != 0
    assert list((tmp_path / "out").iterdir()) == []


@pytest.mark.parametrize("files_ok", [True, False])
def test_loop_prunes_pairs_but_keeps_last_complete(
    env: dict[str, str], tmp_path: Path, files_ok: bool
) -> None:
    out = tmp_path / "out"
    for i in (1, 2, 3):  # bg-1 最旧；只有 bg-1、bg-2 是完整的
        (out / f"bg-{i}.dump").write_text("x")
        os.utime(out / f"bg-{i}.dump", (i, i))
        if i < 3:
            (out / f"bg-{i}.files").mkdir()
            os.utime(out / f"bg-{i}.files", (i, i))
    if not files_ok:
        env["FILES_SRC"] = str(tmp_path / "missing")
    log = tmp_path / "log"
    with log.open("w") as f:
        p = subprocess.Popen(["sh", str(SCRIPTS / "backup-loop.sh")], env=env, stdout=f, stderr=f)
        try:
            for _ in range(100):
                if "清理旧备份：bg-1.dump" in log.read_text():
                    break
                time.sleep(0.05)
            time.sleep(0.3)
            p.terminate()
            assert p.wait(5) == 0  # 收到停止信号马上退出
        finally:
            p.kill()
    left = {x.name for x in out.iterdir() if x.stem in ("bg-1", "bg-2", "bg-3")}
    kept_complete = {"bg-2.dump", "bg-2.files"}
    assert left == ({"bg-3.dump"} | (set() if files_ok else kept_complete))
