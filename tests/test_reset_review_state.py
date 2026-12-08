"""`make reset` (scripts/reset_review_state.py): deletes only the review state, never in use."""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from pathlib import Path
from types import ModuleType

import pytest

from config.settings import PROJECT_ROOT


def _reset_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "reset_review_state", PROJECT_ROOT / "scripts" / "reset_review_state.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reset_deletes_database_and_sidecars_only(make_settings, tmp_path: Path) -> None:
    module = _reset_module()
    settings = make_settings()
    database = Path(settings.GRAPH_MEMORY_URL)
    for suffix in ("", "-wal", "-shm"):
        Path(f"{database}{suffix}").write_bytes(b"state")
    unrelated = tmp_path / "keep.sqlite.bak"
    unrelated.write_bytes(b"keep")

    removed = module.reset(settings)

    assert removed == [database, Path(f"{database}-wal"), Path(f"{database}-shm")]
    assert not any(Path(f"{database}{s}").exists() for s in ("", "-wal", "-shm", "-journal"))
    assert unrelated.read_bytes() == b"keep"


def test_reset_without_saved_state_deletes_nothing(make_settings) -> None:
    assert _reset_module().reset(make_settings()) == []


def test_reset_resolves_relative_path_like_the_app(make_settings) -> None:
    module = _reset_module()
    settings = make_settings(GRAPH_MEMORY_URL="files/checkpoints.sqlite")
    assert module.state_files(settings)[0] == PROJECT_ROOT / "files" / "checkpoints.sqlite"


def test_locked_database_stops_before_deleting_anything(
    make_settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _reset_module()
    settings = make_settings()
    database = Path(settings.GRAPH_MEMORY_URL)
    database.write_bytes(b"state")
    wal = Path(f"{database}-wal")
    wal.write_bytes(b"state")

    def locked(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError(13, "in use", str(self))

    monkeypatch.setattr(Path, "unlink", locked)
    with pytest.raises(module.ReviewStateInUseError):
        module.reset(settings)
    monkeypatch.undo()
    assert database.exists() and wal.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to delete an open file")
def test_open_database_is_reported_in_use_on_windows(make_settings) -> None:
    module = _reset_module()
    settings = make_settings()
    connection = sqlite3.connect(settings.GRAPH_MEMORY_URL)
    try:
        connection.execute("create table t (x)")
        with pytest.raises(module.ReviewStateInUseError):
            module.reset(settings)
    finally:
        connection.close()
    assert module.reset(settings) == [Path(settings.GRAPH_MEMORY_URL)]


def test_main_reports_in_use_and_exits_1(
    make_settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _reset_module()
    settings = make_settings()

    def in_use(_settings: object) -> list[Path]:
        raise module.ReviewStateInUseError(settings.GRAPH_MEMORY_URL)

    monkeypatch.setattr(module, "get_settings", lambda: settings)
    monkeypatch.setattr(module, "reset", in_use)
    assert module.main() == 1
    assert "Stop the server" in capsys.readouterr().err
