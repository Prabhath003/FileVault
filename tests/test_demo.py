"""The browser-only GitHub Pages demo is assembled from the real UI plus ``demo/demo-api.js``."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "src" / "filevault" / "web" / "static"


@pytest.fixture(scope="module")
def build_demo():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("build_demo", ROOT / "scripts" / "build_demo.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_demo"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def demo_dir(build_demo, tmp_path: Path) -> Path:  # type: ignore[no-untyped-def]
    return build_demo.build(tmp_path)  # type: ignore[no-any-return]


def test_build_contains_ui_and_backend(demo_dir: Path) -> None:
    names = {p.name for p in demo_dir.iterdir()}
    assert {"index.html", "share.html", "app.js", "lib.js", "share.js", "style.css"} <= names
    assert {"demo-api.js", ".nojekyll"} <= names


def test_ui_files_are_copied_unmodified(demo_dir: Path) -> None:
    # The demo must run the *real* UI code, so it can never drift from the product.
    for name in ("app.js", "lib.js", "share.js", "style.css"):
        assert (demo_dir / name).read_bytes() == (UI / name).read_bytes()


def test_backend_loads_before_the_ui(demo_dir: Path) -> None:
    for page, ui_script in (("index.html", "app.js"), ("share.html", "share.js")):
        html = (demo_dir / page).read_text()
        assert html.index('src="demo-api.js"') < html.index(f'src="{ui_script}"')
        assert 'http-equiv="Content-Security-Policy"' in html
        assert "connect-src 'self'" in html and "default-src 'none'" in html


def test_banner_only_on_the_app_page(demo_dir: Path) -> None:
    assert 'id="demo-reset"' in (demo_dir / "index.html").read_text()
    assert "demo-banner" not in (demo_dir / "share.html").read_text()


def test_build_is_repeatable(build_demo, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    build_demo.build(tmp_path)
    (tmp_path / "demo" / "stale.txt").write_text("old")
    build_demo.build(tmp_path)
    assert not (tmp_path / "demo" / "stale.txt").exists()


def test_build_fails_loudly_if_the_ui_markup_changes(build_demo) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(SystemExit, match="build_demo"):
        build_demo.transform("<html></html>", name="index.html", banner=True)


def test_share_links_are_relative_so_they_work_under_any_path() -> None:
    app_js = (UI / "app.js").read_text()
    assert "location.origin" not in app_js
    assert "new URL(`share.html#" in app_js


def test_backend_has_no_network_or_unsafe_patterns() -> None:
    source = (ROOT / "demo" / "demo-api.js").read_text()
    assert not re.search(r"https?://", source), "the demo must never contact another host"
    for banned in ("innerHTML", "eval(", "new Function", "document.write", "importScripts"):
        assert banned not in source
    # Only same-origin API calls are intercepted; everything else passes through untouched.
    assert 'const API = "/api/v1"' in source and "realFetch(input, init)" in source


def test_backend_implements_every_endpoint_the_ui_calls() -> None:
    backend = (ROOT / "demo" / "demo-api.js").read_text()
    ui = (UI / "app.js").read_text() + (UI / "share.js").read_text()
    called = set(re.findall(r"/api/v1(/[a-z]+)", ui)) | set(re.findall(r"api\(`(/[a-z]+)", ui))
    for prefix in sorted(called):
        assert f'"{prefix}' in backend or f"`{prefix}" in backend, f"demo backend lacks {prefix}"
