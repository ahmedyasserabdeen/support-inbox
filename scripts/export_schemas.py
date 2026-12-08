"""Generate docs/api_integration/schemas/*.json from the Pydantic models (`make schemas`).

The schemas are never written by hand; tests/test_docs.py fails when they are stale.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, get_args

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.error_handlers import HTTP_CODES, STATUS_BY_CODE  # noqa: E402
from src.api.schemas.requests import TicketCreate  # noqa: E402
from src.api.schemas.responses import (  # noqa: E402
    ErrorResponse,
    HealthResponse,
    QueueResponse,
    TriageAllAccepted,
)
from src.graph.nodes.policy import (  # noqa: E402
    REASON_FALLBACK,
    REASON_INJECTION,
    REASON_LOW_CONFIDENCE,
    REASON_SECURITY,
)
from src.graph.reply_guard import RULES  # noqa: E402
from src.utils.models import (  # noqa: E402
    CATEGORIES,
    FLAG_EMPTY,
    FLAG_INJECTION,
    FLAG_MALFORMED,
    FLAG_TRUNCATED,
    PRIORITIES,
    EvalDocument,
    ReviewAction,
    ReviewDecision,
    Source,
    TicketRecord,
    TicketStatus,
)

SCHEMA_DIR = ROOT / "docs" / "api_integration" / "schemas"


def _schemas(models: dict[str, type[BaseModel]]) -> dict[str, Any]:
    return {name: model.model_json_schema(by_alias=False) for name, model in models.items()}


def build_documents() -> dict[str, Any]:
    """Every generated document, keyed by file name."""
    return {
        "request_schema.json": _schemas(
            {"TicketCreate": TicketCreate, "ReviewDecision": ReviewDecision}
        ),
        "response_schema.json": _schemas(
            {
                "HealthResponse": HealthResponse,
                "QueueResponse": QueueResponse,
                "TicketDetail": TicketRecord,
                "TriageAllAccepted": TriageAllAccepted,
                "ErrorResponse": ErrorResponse,
            }
        ),
        "eval_results_schema.json": EvalDocument.model_json_schema(),
        "enums.json": {
            "category": list(CATEGORIES),
            "priority": list(PRIORITIES),
            "source": list(get_args(Source)),
            "ticket_status": list(get_args(TicketStatus)),
            "review_action": list(get_args(ReviewAction)),
            "flag": [FLAG_EMPTY, FLAG_TRUNCATED, FLAG_INJECTION, FLAG_MALFORMED],
            "escalation_reason": [
                REASON_FALLBACK,
                REASON_INJECTION,
                REASON_SECURITY,
                REASON_LOW_CONFIDENCE,
            ],
            "reply_guard_rule": [rule.name for rule in RULES],
            "error_code": sorted(
                {*STATUS_BY_CODE, *HTTP_CODES.values(), "validation_error", "internal_error"}
            ),
        },
    }


def render(document: Any) -> str:
    """Stable JSON text (sorted keys, trailing newline)."""
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> int:
    """Write every schema file."""
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    for name, document in build_documents().items():
        (SCHEMA_DIR / name).write_text(render(document), encoding="utf-8", newline="\n")
        sys.stdout.write(f"wrote {SCHEMA_DIR.relative_to(ROOT) / name}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
