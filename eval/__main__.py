"""`python -m eval` (what `make eval` runs).

Exit code 1 only when no model call succeeded, or when a data file can't be read.
"""

from __future__ import annotations

import asyncio
import sys

from config.logger import get_logger, setup_logging
from config.settings import get_settings
from eval.runner import run_eval
from src.utils.exceptions import DataFileError

logger = get_logger("eval")


def main() -> int:
    """Run the eval and return the process exit code."""
    settings = get_settings()
    setup_logging(settings)
    try:
        outcome = asyncio.run(run_eval(settings))
    except DataFileError as exc:
        logger.error("eval cannot start: %s", exc.message)
        return 1
    return outcome.exit_code


if __name__ == "__main__":
    sys.exit(main())
