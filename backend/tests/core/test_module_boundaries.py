"""S1-AC-07（后端部分）：跨模块越界导入会让检查失败。"""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
LINT = Path(sys.executable).with_name("lint-imports")


def _write(root: Path, rel: str, content: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": f"{root}{os.pathsep}{BACKEND}"}
    return subprocess.run(
        [str(LINT), "--config", str(BACKEND / ".importlinter"), "--no-cache"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _base_tree(root: Path) -> None:
    for rel in (
        "app/__init__.py",
        "app/core/__init__.py",
        "app/plt/__init__.py",
        "app/plt/models.py",
        "app/plt/service/__init__.py",
        "app/plt/service/events.py",
        "app/ses/__init__.py",
    ):
        _write(root, rel)


def test_real_project_passes():
    result = _run(BACKEND)
    assert result.returncode == 0, result.stdout + result.stderr


def test_import_through_service_is_allowed(tmp_path: Path):
    _base_tree(tmp_path)
    _write(tmp_path, "app/ses/logic.py", "from app.plt.service import events\n")
    assert _run(tmp_path).returncode == 0


def test_import_of_other_module_internals_fails(tmp_path: Path):
    _base_tree(tmp_path)
    _write(tmp_path, "app/ses/logic.py", "from app.plt import models\n")
    result = _run(tmp_path)
    assert result.returncode != 0
    assert "app.ses.logic -> app.plt.models" in result.stdout


def test_core_importing_business_module_fails(tmp_path: Path):
    _base_tree(tmp_path)
    _write(tmp_path, "app/core/bad.py", "import app.plt.service\n")
    result = _run(tmp_path)
    assert result.returncode != 0
    assert "app.core.bad -> app.plt.service" in result.stdout
