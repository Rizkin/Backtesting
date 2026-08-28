"""UI-02 progress JSONL and the core/UI import firewall."""

from __future__ import annotations

import ast
import json
import time
from pathlib import Path

from typer.testing import CliRunner

from levbt.cli import app
from levbt.obs.progress import Progress

_SRC = Path(__file__).resolve().parents[2] / "src" / "levbt"


def test_progress_noop_without_path(tmp_path: Path) -> None:
    prog = Progress(job_id="j", path=None)
    prog.emit(stage="x", step=1, total=2)
    prog.done()


def test_progress_jsonl_terminal(tmp_path: Path) -> None:
    path = tmp_path / "p.jsonl"
    prog = Progress(job_id="j1", path=path)
    prog.emit(stage="bars", step=1, total=10, msg="go")
    time.sleep(1.05)
    prog.emit(stage="bars", step=2, total=10, msg="go")
    prog.done(run_id="run-1")
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    assert lines[-1]["stage"] == "done"
    assert lines[-1]["run_id"] == "run-1"
    assert all("ts" in row for row in lines)


def test_version_with_progress_flag(tmp_path: Path) -> None:
    path = tmp_path / "v.jsonl"
    result = CliRunner().invoke(app, ["--progress", str(path), "--job-id", "j", "version"])
    assert result.exit_code == 0
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    assert lines[-1]["stage"] == "done"


def test_version_without_progress_still_prints() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.stdout


def _imports_levbt_ui(path: Path) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("levbt.ui"):
            return True
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "levbt.ui" or alias.name.startswith("levbt.ui."):
                    return True
    return False


def test_core_does_not_import_ui() -> None:
    offenders: list[str] = []
    for path in _SRC.rglob("*.py"):
        rel = path.relative_to(_SRC)
        if rel.parts[0] == "ui":
            continue
        # The `levbt ui` command is the UI entry point; it is allowed to import.
        if rel.as_posix() == "cli/ui.py":
            continue
        if _imports_levbt_ui(path):
            offenders.append(str(rel))
    assert offenders == []
