"""The eval harness end to end, offline, on the real 30 tickets with a fake model."""

from __future__ import annotations

import json
import logging

import pytest

from eval.runner import run_eval
from src.llm.service import LLMService
from src.services.triage import TriageService
from src.utils.exceptions import DataFileError, GraphExecutionError
from src.utils.models import EvalDocument
from tests.fakes import ScriptedChatModel, api_connection_error, triage_json

PREDICTION_KEYS = {
    "id",
    "category",
    "priority",
    "summary",
    "suggested_reply",
    "confidence",
    "escalate",
}
TICKET_COUNT = 30
# More scripted answers than any run can use (29 non-empty tickets x up to 3 attempts).
ENOUGH = 100


def _llm(settings, answers: list) -> tuple[LLMService, ScriptedChatModel]:
    model = ScriptedChatModel(script=answers)
    return LLMService(
        settings, model=model, warmup_model=ScriptedChatModel(script=["ready"])
    ), model


async def test_eval_writes_the_brief_shape_for_all_30_tickets(settings) -> None:
    llm, model = _llm(settings, [triage_json(category="billing", priority="high")] * ENOUGH)
    outcome = await run_eval(settings, llm=llm)

    assert outcome.exit_code == 0
    document = json.loads(outcome.results_path.read_text(encoding="utf-8"))
    assert set(document) == {"metrics", "predictions"}
    assert set(document["metrics"]) == {"category_accuracy", "priority_agreement"}
    assert len(document["predictions"]) == TICKET_COUNT
    assert [p["id"] for p in document["predictions"]] == [f"T-{i:03d}" for i in range(1, 31)]
    assert all(set(p) == PREDICTION_KEYS for p in document["predictions"])
    EvalDocument.model_validate(document)
    # Every model answer is billing/high: 3 of 16 labels are billing, 5 of 16 are high.
    assert document["metrics"] == {"category_accuracy": 0.1875, "priority_agreement": 0.3125}
    # T-030 has an empty body: no model call for it.
    assert len(model.calls) == TICKET_COUNT - 1
    assert outcome.model_calls_succeeded == TICKET_COUNT - 1

    report = outcome.report_path.read_text(encoding="utf-8")
    for heading in (
        "## Headline",
        "## Latency and wall-clock",
        "## Reply guard",
        "## Category confusion matrix",
        "## Accuracy by confidence bucket",
        "## Per-ticket results",
    ):
        assert heading in report
    assert "priority within one level" in report
    assert "warm-up call (not a prediction call) | ok" in report
    assert "WARNING" not in report


async def test_no_successful_model_call_exits_non_zero(settings) -> None:
    llm, _ = _llm(settings, [api_connection_error() for _ in range(ENOUGH)])
    outcome = await run_eval(settings, llm=llm)
    assert outcome.exit_code == 1
    assert outcome.model_calls_succeeded == 0
    document = json.loads(outcome.results_path.read_text(encoding="utf-8"))
    assert len(document["predictions"]) == TICKET_COUNT
    assert all(p["escalate"] for p in document["predictions"])


async def test_all_fallback_with_answering_model_exits_zero_with_warning(settings, caplog) -> None:
    llm, _ = _llm(settings, ["I cannot answer that."] * ENOUGH)
    with caplog.at_level(logging.WARNING):
        outcome = await run_eval(settings, llm=llm)
    assert outcome.exit_code == 0
    assert outcome.all_fallback
    assert "every ticket fell back" in outcome.report_path.read_text(encoding="utf-8")
    assert any("every ticket fell back" in r.getMessage() for r in caplog.records)


async def test_a_ticket_whose_graph_fails_still_gets_a_prediction(settings, monkeypatch) -> None:
    original = TriageService.run_ticket

    async def flaky(self, loaded):
        if loaded.ticket.id == "T-002":
            raise GraphExecutionError("boom")
        return await original(self, loaded)

    monkeypatch.setattr(TriageService, "run_ticket", flaky)
    llm, _ = _llm(settings, [triage_json()] * ENOUGH)
    outcome = await run_eval(settings, llm=llm)
    by_id = {p.id: p for p in outcome.document.predictions}
    assert len(by_id) == TICKET_COUNT
    assert by_id["T-002"].escalate and by_id["T-002"].confidence <= 0.3
    assert "graph_error" in outcome.report_path.read_text(encoding="utf-8")


@pytest.mark.parametrize("bad_path", ["TICKETS_PATH", "LABELS_PATH"])
async def test_missing_data_files_raise(make_settings, tmp_path, bad_path: str) -> None:
    settings = make_settings(**{bad_path: str(tmp_path / "missing.json")})
    llm, _ = _llm(settings, [])
    with pytest.raises(DataFileError):
        await run_eval(settings, llm=llm)
