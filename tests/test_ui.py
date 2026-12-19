from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from filevault.app import create_app
from tests.conftest import make_settings

STATIC = Path(__file__).parent.parent / "src" / "filevault" / "web" / "static"


def test_root_redirects_to_ui(client: TestClient) -> None:
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/ui/"


def test_ui_pages_and_assets_are_served(client: TestClient) -> None:
    index = client.get("/ui/")
    assert index.status_code == 200 and "FileVault" in index.text
    for asset in ("app.js", "lib.js", "style.css", "share.html", "share.js"):
        assert client.get(f"/ui/{asset}").status_code == 200, asset


def test_ui_csp_allows_only_same_origin_assets(client: TestClient) -> None:
    csp = client.get("/ui/").headers["content-security-policy"]
    assert "script-src 'self'" in csp and "connect-src 'self'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert "frame-ancestors 'none'" in csp


def test_api_keeps_locked_down_csp(client: TestClient) -> None:
    assert (
        client.get("/healthz").headers["content-security-policy"].startswith("default-src 'none'")
    )


def test_ui_can_be_disabled(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path, ui_enabled=False))
    with TestClient(app) as c:
        assert c.get("/ui/").status_code == 404
        assert c.get("/", follow_redirects=False).status_code == 404


def test_ui_sources_have_no_inline_code_or_unsafe_dom_sinks() -> None:
    """The strict CSP only holds if the UI never relies on inline script/style or innerHTML."""
    for page in STATIC.glob("*.html"):
        html = page.read_text()
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), f"inline script in {page.name}"
        assert " style=" not in html and "<style" not in html, f"inline style in {page.name}"
        assert not re.search(r"\son\w+=", html), f"inline handler in {page.name}"
    for script in STATIC.glob("*.js"):
        source = re.sub(r"^\s*//.*$", "", script.read_text(), flags=re.MULTILINE)  # ignore comments
        for sink in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "document.write",
            "eval(",
            "new Function",
        ):
            assert sink not in source, f"{sink} used in {script.name}"


def test_ui_is_shipped_in_the_wheel_config() -> None:
    # The package directory is picked up by hatch automatically; guard against moving it.
    assert (STATIC / "index.html").is_file() and (STATIC.parent / "__init__.py").is_file()
