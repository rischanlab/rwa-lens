"""Render the paper's figures from the live page, so the paper shows exactly what the site shows.

    python scripts/figures.py            # writes docs/figures/*.png

Serves `site/` on a local port, opens each view in headless Chromium through
Playwright, and screenshots one element per figure at 3x scale.
"""

from __future__ import annotations

import contextlib
import functools
import http.server
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
OUT = ROOT / "docs" / "figures"

#: (file name, URL hash, CSS selector, optional clicks before the shot)
FIGURES = [
    ("overview", "asset=OUSG&month=2026-08", "#overview-chart svg", []),
    ("lanes_demo", "asset=SYNTH-FUND&month=2026-06", "#lanes-chart svg", []),
    (
        "lanes_demo_residual",
        "asset=SYNTH-FUND&month=2026-06",
        "#lanes-chart svg",
        ["#ladder-chart g.node >> nth=5"],
    ),
    ("lanes_ousg", "asset=OUSG&month=2026-08", "#lanes-chart svg", []),
    ("lanes_usyc", "asset=USYC&month=2026-08", "#lanes-chart svg", []),
    ("lanes_ousg_jul", "asset=OUSG&month=2026-07", "#lanes-chart svg", []),
    ("ladder_ousg", "asset=OUSG&month=2026-08", "#ladder-chart svg", []),
    ("ladder_demo", "asset=SYNTH-FUND&month=2026-06", "#ladder-chart svg", []),
    ("ladder_usyc", "asset=USYC&month=2026-08", "#ladder-chart svg", []),
    ("coverage_ousg", "asset=OUSG&month=2026-08", "#coverage-chart svg", []),
    ("coverage_demo", "asset=SYNTH-FUND&month=2026-06", "#coverage-chart svg", []),
    ("months_usyc", "asset=USYC&month=2026-08", "#months-chart svg", []),
    ("months_ousg", "asset=OUSG&month=2026-08", "#months-chart svg", []),
    ("page_demo", "asset=SYNTH-FUND&month=2026-06", "#asset-section", []),
]


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@contextlib.contextmanager
def serve(directory: Path):
    """Serve `directory` on a free local port for the duration of the block."""
    handler = functools.partial(_Quiet, directory=str(directory))
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_address[1]}"
        finally:
            httpd.shutdown()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with serve(SITE) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(
            viewport={"width": 1280, "height": 900}, device_scale_factor=3, color_scheme="light"
        )
        for name, state, selector, clicks in FIGURES:
            page.goto(f"{base}/index.html#{state}&paper=1")
            page.reload()
            page.wait_for_selector("body[data-ready=true]")
            for click in clicks:
                page.locator(click).click()
            # Park the pointer off the charts so no hover tooltip is captured.
            page.mouse.move(2, 2)
            page.wait_for_timeout(300)
            page.locator(selector).first.screenshot(path=str(OUT / f"{name}.png"))
            print(f"wrote {OUT / name}.png")
        browser.close()


if __name__ == "__main__":
    main()
