"""API test client: the real app (lifespan, real data files) with a scripted fake model."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.app import create_app
from src.llm.service import LLMService
from tests.fakes import ScriptedChatModel

ClientFactory = Callable[..., tuple[TestClient, ScriptedChatModel]]


@pytest.fixture
def make_client(make_settings) -> Iterator[ClientFactory]:
    """Start the app with a scripted model; extra keyword arguments override settings."""
    started: list[TestClient] = []

    def factory(
        script: list[Any] | None = None, **overrides: Any
    ) -> tuple[TestClient, ScriptedChatModel]:
        settings = make_settings(**{"GRAPH_MEMORY_BACKEND": "memory", **overrides})
        model = ScriptedChatModel(script=list(script or []))
        client = TestClient(create_app(settings, llm=LLMService(settings, model=model)))
        client.__enter__()
        started.append(client)
        return client, model

    yield factory
    for client in started:
        client.__exit__(None, None, None)
