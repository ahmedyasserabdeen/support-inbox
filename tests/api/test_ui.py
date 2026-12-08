"""The built UI is served on the API's port; without a build, `/` explains how to make one."""

from __future__ import annotations

from pathlib import Path


def test_built_ui_is_served_next_to_the_api(make_client, tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id='root'></div>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ui');", encoding="utf-8")
    client, _ = make_client(FRONTEND_DIST=str(dist))

    page = client.get("/")
    assert page.status_code == 200 and "id='root'" in page.text
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/api/v1/tickets").json()["total"] == 30
    assert client.get("/health").json()["status"] == "ok"
    missing = client.get("/assets/nope.js")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_without_a_build_the_root_page_explains_how_to_build(make_client, tmp_path: Path) -> None:
    client, _ = make_client(FRONTEND_DIST=str(tmp_path / "no-build"))
    page = client.get("/")
    assert page.status_code == 200
    assert "make frontend-build" in page.text
    assert client.get("/api/v1/tickets").status_code == 200
