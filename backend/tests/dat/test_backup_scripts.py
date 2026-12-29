"""S32-AC-08：备份脚本。用假的数据库命令在临时目录里跑真实脚本，不需要容器。"""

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
    # 假 psql：备份内容写到标准输出，清单写到 -v manifest= 给的文件
    (tmp_path / "bin/psql").write_text(
        "#!/bin/sh\nfor a; do case $a in manifest=*) f=${a#manifest=};; esac; done\n"
        'echo x; : >"$DONE_FLAG"\n'
        '[ -z "${NO_MANIFEST:-}" ] || exit 3\n'
        "printf '#manifest 1\\n#end\\n' >\"$f\"\n"
    )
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
        (out / f"bg-{i}.manifest").write_text("m")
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
    kept_complete = {"bg-2.dump", "bg-2.files", "bg-2.manifest"}
    assert left == ({"bg-3.dump", "bg-3.manifest"} | (set() if files_ok else kept_complete))


@pytest.mark.parametrize("manifest_ok", [True, False])
def test_loop_writes_manifest(env: dict[str, str], tmp_path: Path, manifest_ok: bool) -> None:
    """S43-AC-06：自动备份生成清单；清单失败时数据库备份照样保留，不留半份。"""
    if not manifest_ok:
        env["NO_MANIFEST"] = "1"
    out, log = tmp_path / "out", tmp_path / "log"
    with log.open("w") as f:
        p = subprocess.Popen(["sh", str(SCRIPTS / "backup-loop.sh")], env=env, stdout=f, stderr=f)
        try:
            for _ in range(100):
                if "文件备份完成" in log.read_text():
                    break
                time.sleep(0.05)
        finally:
            p.terminate()
            p.wait(5)
    kinds = sorted(x.suffix for x in out.iterdir())
    assert kinds == ([".dump", ".files", ".manifest"] if manifest_ok else [".dump", ".files"])
    assert ("核验清单没有生成" in log.read_text()) is not manifest_ok


def _compare(tmp_path: Path, a: str, b: str) -> subprocess.CompletedProcess[str]:
    for name, body in (("a", a), ("b", b)):
        (tmp_path / name).write_text(body)
    cmd = ["sh", str(SCRIPTS / "compare-manifest.sh"), str(tmp_path / "a"), str(tmp_path / "b")]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30)


def _manifest(*rows: str) -> str:
    return "\n".join(["#manifest 1", *rows, "#end", ""])


def test_compare_manifest(tmp_path: Path) -> None:
    """S43-AC-01、02、05：一致时通过；缺表、行数、金额、内容不同各自写明；清单不完整时失败。"""
    good = _manifest("a.t\t2\t11\tpaid_fen=300", "b.u\t0\t0\t-")
    assert _compare(tmp_path, good, good).returncode == 0
    for other, message in [
        (_manifest("a.t\t2\t11\tpaid_fen=300"), "缺少表 b.u（备份时 0 行）"),
        (_manifest("a.t\t0\t0\tpaid_fen=0", "b.u\t0\t0\t-"), "a.t：备份时 2 行，恢复后 0 行"),
        (
            _manifest("a.t\t2\t12\tpaid_fen=200", "b.u\t0\t0\t-"),
            "备份时 paid_fen=300，恢复后 paid_fen=200",
        ),
        (_manifest("a.t\t2\t12\tpaid_fen=300", "b.u\t0\t0\t-"), "a.t：行数相同，但内容"),
        (_manifest("a.t\t2\t11\tpaid_fen=300", "b.u\t0\t0\t-", "c.v\t1\t1\t-"), "多出表 c.v"),
        (
            _manifest("a.t\t2\t12\tpaid_fen=300,x_fen=1", "b.u\t0\t0\t-"),
            "a.t：金额列和备份时不一样",
        ),
        ("#manifest 1\na.t\t2\t11\tpaid_fen=300\n", "核验清单不完整"),
    ]:
        r = _compare(tmp_path, good, other)
        assert r.returncode == 1 and message in r.stderr, r.stderr
    assert _compare(tmp_path, "", good).returncode == 1


def test_check_files(tmp_path: Path) -> None:
    """S43-AC-04：缺附件、大小不对时失败。"""
    (tmp_path / "s").mkdir()
    (tmp_path / "s/a b").write_text("AB")

    def run(listing: str) -> subprocess.CompletedProcess[str]:
        cmd = ["sh", str(SCRIPTS / "check-files.sh"), str(tmp_path)]
        return subprocess.run(cmd, input=listing, capture_output=True, text=True, timeout=30)

    assert run("2 s/a b\n").returncode == 0
    assert run("").returncode == 0
    r = run("2 s/a b\n3 s/none\n")
    assert r.returncode == 1 and "缺少文件 s/none" in r.stderr
    r = run("5 s/a b\n")
    assert r.returncode == 1 and "登记 5 字节，备份里 2 字节" in r.stderr


def test_compare_long_hash(tmp_path: Path) -> None:
    """校验值只差末位也要查出来（不能按浮点数比）。"""
    a, b = (_manifest(f"a.t\t2\t1234567890123456789012{x}\t-") for x in "34")
    assert _compare(tmp_path, a, b).returncode == 1


def test_loop_without_manifest_script(env: dict[str, str], tmp_path: Path) -> None:
    """S43-AC-06：代码更新后容器没重建（没挂 backup-db.sh），照旧备份数据库。"""
    old = tmp_path / "old"
    old.mkdir()
    for name in ("backup-loop.sh", "backup-files.sh"):
        (old / name).write_text((SCRIPTS / name).read_text())
    dump = tmp_path / "bin/pg_dump"
    dump.write_text('#!/bin/sh\nfor a; do f=$a; done\necho x >"$f"\n')
    dump.chmod(0o755)
    log = tmp_path / "log"
    with log.open("w") as f:
        p = subprocess.Popen(["sh", str(old / "backup-loop.sh")], env=env, stdout=f, stderr=f)
        try:
            for _ in range(100):
                if "文件备份完成" in log.read_text():
                    break
                time.sleep(0.05)
        finally:
            p.terminate()
            p.wait(5)
    assert sorted(x.suffix for x in (tmp_path / "out").iterdir()) == [".dump", ".files"]
    assert "请重建 backup 容器" in log.read_text()
