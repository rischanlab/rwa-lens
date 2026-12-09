# rwa-lens

**Evidence-aware visualization of rule-based transfer categories for tokenized real-world assets (RWAs).**

On chain, a tokenized fund's ERC-20 `Transfer` events mix token creation and destruction (from and to the zero address), transfers to and from issuer contracts, and transfers among other addresses. Summed together, they can make recorded turnover many times larger than what is left once those categories are removed. Ordinary transaction graphs add a second problem: the zero address takes part in every creation and destruction, so a force-directed layout draws it as the hub.

rwa-lens shows **how much recorded volume each classification rule claims, what each address role rests on (an issuer's published list, an archived copy, an explorer label, a synthetic scenario, or nothing), and how much of the supply the retained addresses hold**. Every category, address and number comes from [rwa-liquidity](https://github.com/Atytmr07/rwa-liquidity) (v0.1.1); rwa-lens never reclassifies anything.

What it does not do: a `Transfer` event is not a trade, subscription or redemption by itself, residual turnover is an upper bound on transfers between unidentified addresses and not a measure of trading, and address-level concentration is not beneficial-owner concentration. The categories are rule outputs.

**Live page:** `https://<your-user>.github.io/rwa-lens/` (after you enable GitHub Pages, see below)

![The event-level views for the synthetic SYNTH-FUND dataset](docs/figures/page_demo.png)

## The views

| View | Question it answers | How |
|---|---|---|
| **Across assets** | Which assets' turnover depends most on classification? | Recorded turnover (hollow) against residual turnover (filled) for every asset in a month, on a log axis, sorted by the classification factor *F*, with a status symbol for no transfers, not measured, unreconciled ledger, undefined *F* and low coverage. |
| **Role lanes** (formerly lifecycle lanes) | Through which roles are transfer events recorded, and what does each role rest on? | Addresses sit in role lanes: source → other addresses (default role) → intermediaries → issuer → sink. Lanes are roles, not a trace of token units. The zero address is split into a source and a sink. Edge colour is the category; a glyph beside each issuer and pool gives its evidence source type (● issuer list, ◆ listed as deprecated, ◐ archived list, ○ explorer label, △ scenario-defined, ? not known). Node height is closing balance (a stock), edge width the month's volume (a flow). |
| **Category-ablation ladder** | Which category moved the number? | Recorded turnover with each category removed in a fixed display order (not the classifier's precedence; categories are mutually exclusive). For event data it also lists residual turnover under two alternative definitions, marked as not pipeline rules. |
| **Address-balance coverage** | How much of the supply do the retained addresses hold? | Supply split into listed pools (hatched; beneficiaries not resolved in this data), the ten largest retained addresses and the rest, with all-address, retained-address and conditional retained-address HHI on common axes, so HHI<sub>ret</sub> = C² · HHI<sub>cond</sub> is visible. Below the 50% coverage floor (a reporting convention), conditional values are drawn dotted and flagged. |
| **Month by month** | Is the gap stable? | Category composition, recorded and residual turnover, and coverage for each month of the panel. |
| **Check it yourself** | Can I reproduce this figure without trusting the authors? | For every asset-month with an event file, the browser downloads the file, checks its SHA-256 against `site/data/checks.json` and `SHA256SUMS`, classifies every event again with the precedence rules in `site/assets/verify.js`, sums raw amounts exactly with `BigInt`, and compares counts, volumes, *T*<sub>all</sub> and *T*<sub>res</sub> with the panel. Every event is listed with Etherscan links and can be downloaded as CSV. |
| **Evidence registry** | What does each address role rest on, and since when? | All 27 roles with evidence type, source and archived links, last check date, verification status and, for roles on an issuer page, a strip of the page's Internet Archive versions marking which ones list the address. Downloadable as JSON or CSV. |

Every chart has a table view, keyboard-focusable marks, and a light and dark theme. The category colours were checked for colour-vision-deficiency separation across all pairs with a palette validator, and every category also differs in stroke pattern or lane position. Screen-reader testing with users has not been done. Evidence is never encoded by colour.

## Data

| Dataset | Level | Real? | What it shows |
|---|---|---|---|
| `data/panel/panel.csv` | asset-month aggregates, 16 assets × 9 months (Dec 2025 to Aug 2026) | **real**, on-chain | rwa-liquidity's `paper/panel.csv`. Category volumes, turnover and coverage, but no addresses, so its lanes are aggregate. |
| `data/real_2026-08/` | event level, OUSG and USYC, August 2026 | **real**, on-chain | Every Transfer event of the two tokens in blocks 25,656,293 to 25,878,704 and the closing balance of every address, replayed with rwa-liquidity v0.1.1. Attached to the panel's August month, so the page draws real lanes for it. Category counts, volumes and ownership figures equal the panel's. See `data/real_2026-08/README.md`. |
| `data/events_2026-08/` | event level, all 15 measured tokens, August 2026 | **real**, on-chain | Every Transfer event (4,728 in total) exported with the pipeline's own scan and category column, amounts as exact integers. Per-category counts and volumes equal the panel row for every token. Copied to `site/data/events/` for the browser check. |
| `data/evidence/address_evidence.csv` | one row per (asset, address, role) | **real**, Web sources | The dated evidence manifest: evidence type, primary and archived URL, access date, validity dates, verification status and notes. |
| `data/web_evidence/` | Web pages | **real**, collected 30 Nov 2026 | `results.json` (which addresses each live page and each Internet Archive version lists), the raw CDX responses, the collection log and the scripts that produced them (`collect.py`, `export_all.sh`, `export_balances.py`). The archived HTML itself (8.2 MB) is not committed; `collect.py` downloads it again. |
| `data/sample/` | event level | synthetic | rwa-liquidity's own sample (SYNTH-TBILL, SYNTH-GOLD, SYNTH-CREDIT), copied unchanged. |
| `data/demo/` | event level | synthetic | SYNTH-FUND, built by `data/demo/build.py` in the same schema, with scenario-defined issuer contracts and a lending pool, the two mechanisms the sample lacks. Its roles are marked `scenario_defined`, never as issuer documentation. Its addresses are declared in `data/demo/demo_addresses.toml` in rwa-liquidity's known-addresses schema. |

Synthetic datasets are labelled as such on every view.

## Quick start

```bash
git clone https://github.com/<your-user>/rwa-lens
cd rwa-lens
python -m venv .venv && source .venv/bin/activate
pip install -e .

# Rebuild the bundle the page reads (it is committed, so this step is optional).
rwa-lens build \
  --events "data/real_2026-08=rwa-liquidity replay" \
  --events "data/sample=rwa-liquidity sample" \
  --events "data/demo=synthetic demo" \
  --addresses data/demo/demo_addresses.toml

# Copy the event files, join the archive history to the evidence manifest and write SHA256SUMS.
python scripts/build_checks.py

# Open the page.
python -m http.server -d site 8000   # then visit http://localhost:8000
```

The page has no dependencies and no build step: `site/` is plain HTML, CSS and JavaScript reading `site/data/bundle.json`.

## Build the views for a real asset

The event-level views need transfers and balances, which come from an Ethereum JSON-RPC node. rwa-lens collects one asset-month through rwa-liquidity's `EvmRpcSource`, using rwa-liquidity's own issuer list:

```bash
export EVM_RPC_URL=https://your-ethereum-node   # optional; rwa-liquidity defaults to a public endpoint
rwa-lens fetch --asset ethereum:0x1b19c19393e2d034d8ff31ff34c81252fcbbee92 --month 2026-08 --out data/ousg-2026-08
rwa-lens build --events "data/ousg-2026-08=OUSG on-chain" \
  --events "data/sample=rwa-liquidity sample" --events "data/demo=synthetic demo" \
  --addresses data/demo/demo_addresses.toml
```

The fetched directory has the same three CSVs as rwa-liquidity's sample and a `dataset.json` with `"synthetic": false`, so the page labels it as real.

## Publish on GitHub Pages

1. Push this repository to GitHub.
2. In **Settings → Pages**, set **Source** to **GitHub Actions**.
3. Every push to `main` runs `.github/workflows/pages.yml`, which installs rwa-liquidity, rebuilds the bundle, runs `scripts/build_checks.py` and deploys `site/`.
4. Replace the placeholder repository and site URLs (`REPLACE`) in both papers once the repository exists.

`.github/workflows/ci.yml` runs the linter, the tests (including a headless-browser check of every view) and a check that the committed bundle matches the committed data.

## Fidelity to rwa-liquidity

* Categories come from `rwa_liquidity.paper.categorize`, the function that writes the paper's panel.
* Issuer and pool addresses come from rwa-liquidity's `known_addresses.toml`. rwa-lens turns the comment beside each address and the `# Listed by ...` line above it into one record per (asset, address, role) with a `source_type` (`official_issuer`, `official_issuer_archived`, `explorer_label`, `scenario_defined`, `not_known`), a `source_url` and the window in which the registry was checked. The registry has no validity dates. `data/evidence/address_evidence.csv` adds them where a source states them, and `scripts/build_checks.py` joins each role to the Internet Archive versions of its issuer page, so the registry view shows for which months the archive attests a role.
* Event-level datasets are loaded through `rwa_liquidity.demo.load_demo_dataset`, so they pass rwa-liquidity's schema validation.
* `tests/test_parity.py` recomputes every event-level number with `rwa_liquidity.paper.build_panel` and checks that the page shows the same value, and checks that values read from the panel pass through unchanged. This catches export errors but would pass an error shared with rwa-liquidity.
* `tests/test_independent.py` does not reuse the checked code: hand-labelled precedence cases, a plain-Python recomputation of SYNTH-FUND, and status checks for every missing or invalid panel cell.
* `scripts/check_numbers.py` recomputes every panel, synthetic and baseline number with the standard library only and writes `docs/NUMERICAL_VALIDATION.md`.
* `scripts/patterns.py` finds double-logged redemptions, same-transaction round trips and residual exits in every August 2026 event file by exact integer matching (`docs/patterns_2026-08.json`).
* `scripts/web_evidence_analysis.py` computes month-by-month attestation of each issuer role and residual turnover under four evidence policies (`docs/web_evidence_2026-08.json`).
* `tests/test_checks.py` checks the hashes, the archive history in the registry and the browser-side recomputation.

## Repository layout

```
src/rwa_lens/      evidence.py  address labels and their sources
                   activity.py  turnover decomposition and the ladder
                   ownership.py coverage decomposition and the supply split
                   graph.py     role lanes, aggregated edges, evidence classes
                   datasets.py  reading rwa-liquidity's outputs
                   bundle.py    the JSON the page reads
                   cli.py       rwa-lens build | fetch
site/              the page (index.html, assets/app.js, assets/verify.js, assets/style.css,
                   data/bundle.json, data/checks.json, data/evidence.json, data/events/, SHA256SUMS)
data/              panel, August 2026 event files, evidence manifest, Web evidence,
                   rwa-liquidity sample, synthetic demo
scripts/build_checks.py   event files, checks, evidence history and hashes for the page
scripts/patterns.py       exact event patterns
scripts/web_evidence_analysis.py  attestation and evidence policies
scripts/fig_*.py          paper figures (panel_x, archive timeline)
scripts/figures.py renders the paper's figures from the page
scripts/baseline.py force-directed baselines and their statistics (docs/baseline_stats.json)
scripts/check_numbers.py standalone recomputation of the paper's numbers
tests/             parity with rwa-liquidity, graph, ownership, evidence, bundle, page
```

## Regenerate the figures

```bash
pip install playwright && python -m playwright install chromium
python scripts/figures.py        # writes docs/figures/*.png
pip install networkx matplotlib
python scripts/baseline.py       # writes the baseline figures and docs/baseline_stats.json
python scripts/check_numbers.py  # writes docs/NUMERICAL_VALIDATION.md and docs/dataset_table.tex
python scripts/patterns.py       # writes docs/patterns_2026-08.json
python scripts/web_evidence_analysis.py  # writes docs/web_evidence_2026-08.json
python scripts/fig_panel_x.py    # Fig. 2 of the ICBDA paper
python scripts/fig_web_timeline.py  # Fig. 1 of the TWEB paper
```

## Licence

MIT. rwa-liquidity is MIT-licensed; its sample data and panel are redistributed here under that licence.
