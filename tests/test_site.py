"""The page loads the bundle and draws every view without a script error."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from figures import serve  # noqa: E402


@pytest.fixture(scope="module")
def page(tmp_path_factory, bundle):
    site = tmp_path_factory.mktemp("site")
    for path in (ROOT / "site").rglob("*"):
        if path.is_file() and path.name != "bundle.json":
            target = site / path.relative_to(ROOT / "site")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
    (site / "data").mkdir(exist_ok=True)
    (site / "data" / "bundle.json").write_text(json.dumps(bundle, default=str))
    try:
        pw = sync_api.sync_playwright().start()
        browser = pw.chromium.launch()
    except Exception as error:  # browser not installed
        pytest.skip(f"no browser: {error}")
    with serve(site) as base:
        page = browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.base, page.errors = base, errors  # type: ignore[attr-defined]
        yield page
    browser.close()
    pw.stop()


@pytest.mark.parametrize("symbol", ["SYNTH-FUND", "OUSG", "USYC", "PAXG", "SYNTH-TBILL", "USDM"])
def test_views_render(page, symbol):
    page.goto(f"{page.base}/index.html#asset={symbol}")
    page.reload()
    page.wait_for_selector("body[data-ready=true]")
    assert page.locator("#asset-symbol").inner_text() == symbol
    assert page.locator("#overview-chart svg").count() == 1
    assert page.locator("#lanes-chart svg").count() == 1
    assert page.errors == []


def test_ladder_step_fades_lifecycle_edges(page):
    page.goto(f"{page.base}/index.html#asset=SYNTH-FUND&month=2026-06")
    page.reload()
    page.wait_for_selector("body[data-ready=true]")
    assert page.locator("#lanes-chart g.faded").count() == 0
    page.locator("#ladder-chart g.node").nth(5).click()
    assert page.locator("#lanes-chart g.faded").count() > 0
    assert page.errors == []
