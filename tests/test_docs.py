"""Docs gate: links resolve, generated schemas are fresh, docs cover the code."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from config.settings import PROJECT_ROOT, Settings

MARKDOWN = [
    PROJECT_ROOT / "README.md",
    PROJECT_ROOT / "AGENTS.md",
    *sorted((PROJECT_ROOT / "docs").rglob("*.md")),
]
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_SLUG_DROP = re.compile(r"[^\w\- ]")
AGENTS_MAX_LINES = 60


def _heading_slugs(path: Path) -> set[str]:
    """GitHub's heading anchors: lowercase, punctuation dropped except - and _, spaces to -.

    Headings inside fenced code blocks are skipped; repeated slugs get -1, -2, ... as on GitHub.
    """
    slugs: set[str] = set()
    seen: dict[str, int] = {}
    in_fence = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        match = None if in_fence else _HEADING.match(line)
        if match is None:
            continue
        slug = _SLUG_DROP.sub("", match.group(1).strip().lower()).replace(" ", "-")
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        slugs.add(slug if count == 0 else f"{slug}-{count}")
    return slugs


def _anchor_resolves(path: Path, anchor: str) -> bool:
    """True when there is no anchor, the target is not Markdown, or a heading has that slug."""
    return not anchor or path.suffix != ".md" or anchor in _heading_slugs(path)


@pytest.mark.parametrize("path", MARKDOWN, ids=lambda p: str(p.relative_to(PROJECT_ROOT)))
def test_relative_links_resolve(path: Path) -> None:
    missing = []
    for target in _LINK.findall(path.read_text(encoding="utf-8")):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        relative, _, anchor = target.partition("#")
        resolved = path.parent / relative if relative else path
        if not resolved.exists() or not _anchor_resolves(resolved, anchor):
            missing.append(target)
    assert missing == [], f"broken links in {path.name}: {missing}"


def test_heading_slugs_follow_github_rules(tmp_path: Path) -> None:
    doc = tmp_path / "doc.md"
    doc.write_text(
        "# Install & run\n## Where it fails, and why\n```bash\n# not a heading\n```\n"
        "## Decisions & trade-offs\n## Notes\n## Notes\n## `make eval`\n",
        encoding="utf-8",
    )
    assert _heading_slugs(doc) == {
        "install--run",
        "where-it-fails-and-why",
        "decisions--trade-offs",
        "notes",
        "notes-1",
        "make-eval",
    }


def _export_module():
    spec = importlib.util.spec_from_file_location(
        "export_schemas", PROJECT_ROOT / "scripts" / "export_schemas.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generated_schemas_are_fresh() -> None:
    module = _export_module()
    for name, document in module.build_documents().items():
        committed = (module.SCHEMA_DIR / name).read_text(encoding="utf-8")
        assert committed == module.render(document), f"{name} is stale: run make schemas"


def test_config_doc_lists_every_setting() -> None:
    text = (PROJECT_ROOT / "docs" / "config.md").read_text(encoding="utf-8")
    missing = [name for name in Settings.model_fields if f"`{name}`" not in text]
    assert missing == []


def test_collection_covers_every_api_route(settings) -> None:
    from src.app import create_app

    collection = json.loads(
        (PROJECT_ROOT / "docs/api_integration/collections/collection.json").read_text("utf-8")
    )
    documented = {
        (item["request"]["method"], item["request"]["url"].replace("{{base_url}}", ""))
        for item in collection["item"]
    }
    routes = {
        (method, route.path.replace("{ticket_id}", "{{ticket_id}}"))
        for route in create_app(settings).routes
        if isinstance(route, APIRoute) and route.include_in_schema
        for method in route.methods
    }
    assert routes - documented == set()


def test_agents_md_is_short() -> None:
    lines = (PROJECT_ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines()
    assert len(lines) <= AGENTS_MAX_LINES


def test_readme_has_the_required_sections() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    for heading in (
        "## Overview",
        "## Install & run",
        "## Environment variables",
        "## Run the eval",
        "## Architecture",
        "## Decisions & trade-offs",
        "## Limitations",
        "## Next steps",
        "## Not finished",
    ):
        assert heading in readme, heading
    for name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"):
        assert name in readme
    assert readme.count("```mermaid") >= 2
