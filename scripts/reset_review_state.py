"""Delete the saved review queue (`make reset`), so the next start seeds every ticket as new.

Only the SQLite review state goes: the GRAPH_MEMORY_URL file and its -wal, -shm and -journal
files, resolved exactly as the app resolves them. data/ and the logs are never touched.
Stop the server first: on Windows the open database cannot be deleted, and this script says so.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import Settings, get_settings  # noqa: E402

SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


class ReviewStateInUseError(RuntimeError):
    """The review database is open in another process, most likely a running server."""


def state_files(settings: Settings) -> list[Path]:
    """Every file that can hold the review state, main database first."""
    database = settings.resolve_path(settings.GRAPH_MEMORY_URL)
    return [database, *(database.with_name(database.name + s) for s in SQLITE_SIDECARS)]


def reset(settings: Settings) -> list[Path]:
    """Delete the review state files that exist and return them, main database first.

    Raises ReviewStateInUseError when a file is locked; the main database goes first, so a
    running server stops the reset before anything is deleted.
    """
    removed: list[Path] = []
    for path in state_files(settings):
        try:
            path.unlink()
        except FileNotFoundError:
            continue
        except PermissionError as exc:
            raise ReviewStateInUseError(str(path)) from exc
        removed.append(path)
    return removed


def _display(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def main() -> int:
    """Delete the review state and report what went."""
    try:
        removed = reset(get_settings())
    except ReviewStateInUseError as exc:
        sys.stderr.write(
            f"reset: {_display(Path(str(exc)))} is in use. "
            "Stop the server (make run / make dev), then run make reset again.\n"
        )
        return 1
    if not removed:
        sys.stdout.write("reset: no saved review queue, nothing to delete\n")
        return 0
    for path in removed:
        sys.stdout.write(f"reset: deleted {_display(path)}\n")
    sys.stdout.write("reset: the next start seeds every ticket from data/tickets.json as new\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
