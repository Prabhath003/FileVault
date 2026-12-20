#!/usr/bin/env python3
"""Build the browser-only FileVault demo for GitHub Pages.

The demo is the *real* web UI (``src/filevault/web/static``) plus ``demo/demo-api.js``, a script
that answers the UI's ``/api/v1`` calls inside the browser (IndexedDB + WebCrypto). Nothing here
is a fork of the UI, so the demo cannot drift from the product.

Usage: ``python scripts/build_demo.py OUTPUT_DIR``  (the demo is written to ``OUTPUT_DIR/demo``).
Standard library only, so the docs workflow needs no extra dependencies.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "src" / "filevault" / "web" / "static"
DEMO = ROOT / "demo"

COPIED = ("app.js", "lib.js", "share.js", "style.css")
LIVE_SERVER = "https://github.com/Prabhath003/FileVault#quick-start"

# No network is needed: everything is same-origin, so the demo can use a strict policy.
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'"
)

BANNER = f"""<div class="demo-banner" role="note">
    <strong>Browser-only demo.</strong>
    <span>Everything runs in this page: files are encrypted with AES-256-GCM (WebCrypto) and
    stored in this browser only. Nothing is uploaded. Not for real data.</span>
    <span class="spacer"></span>
    <button type="button" id="demo-reset">Reset demo data</button>
    <a href="{LIVE_SERVER}">Run the real server</a>
  </div>
"""


def _inject(html: str, marker: str, addition: str, *, after: bool, name: str) -> str:
    if html.count(marker) != 1:
        raise SystemExit(f"build_demo: expected exactly one {marker!r} in {name}")
    return html.replace(marker, marker + addition if after else addition + marker)


def transform(html: str, *, name: str, banner: bool) -> str:
    csp = f'\n  <meta http-equiv="Content-Security-Policy" content="{CSP}">'
    html = _inject(html, '<meta charset="utf-8">', csp, after=True, name=name)
    # Classic script, loaded before the (deferred) module UI, installs the in-browser API.
    ui_script = "app.js" if name == "index.html" else "share.js"
    first_script = f'<script src="{ui_script}" type="module" defer></script>'
    backend = '<script src="demo-api.js"></script>\n  '
    html = _inject(html, first_script, backend, after=False, name=name)
    if banner:
        html = _inject(html, "<body>\n", "  " + BANNER, after=True, name=name)
    return html


def build(out_dir: Path) -> Path:
    target = out_dir / "demo"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for name in COPIED:
        shutil.copy2(UI / name, target / name)
    shutil.copy2(DEMO / "demo-api.js", target / "demo-api.js")
    for name, banner in (("index.html", True), ("share.html", False)):
        html = (UI / name).read_text(encoding="utf-8")
        (target / name).write_text(transform(html, name=name, banner=banner), encoding="utf-8")
    (target / ".nojekyll").touch()
    return target


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    target = build(Path(argv[1]))
    print(f"demo written to {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
