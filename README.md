# Dealer Lead Checker (`leadcheck`)

A command-line tool that takes a **car dealership homepage URL**, finds the **new-vehicle inventory**, opens a **vehicle details page**, submits a **test inquiry**, and reports whether the **site confirmed receipt**.

- **Zero LLM calls at runtime.** Every decision is a readable, unit-tested rule.
- **Honest outcomes.** Only a visible receipt message or thank-you page counts as `CONFIRMED`. Blocks and silent submissions are labeled as such.
- **Dual-layer verification.** The lead request is identified by our email in its body; its HTTP status, response body and any `leadId`/`confirmationNumber` are checked. A "Thank you" page whose backend rejected the lead is reported as `FALSE_POSITIVE`.
- **Safe mode.** `--intercept` runs the full flow on a real site but answers the lead request with a mocked 200 inside the browser, so nothing reaches the dealer.
- **One submission per site.** No duplicate leads to real dealers.
- **Evidence for every run:** screenshots per stage, a Playwright trace and `result.json`.

## Quick start

```bash
pip install -r requirements.txt
python -m patchright install chrome      # stealth engine (recommended)
python -m playwright install chromium    # fallback engine

python -m leadcheck run https://www.example-dealer.com
python -m leadcheck run --sites-file sites.txt          # batch, one URL per line
```

Other commands:

```bash
python -m leadcheck detect <url>          # read-only: platform, ZIP, inventory link. Sends nothing
python -m leadcheck run <url> --dry-run   # fill the form but do not submit (development only)
python -m leadcheck run <url> --headed    # watch the browser
python -m leadcheck run <url> --intercept # SAFE: full flow, lead request mocked, nothing reaches the dealer
python -m leadcheck doctor <url>          # what bot detectors see (webdriver, UA vs platform, WebGL) + test load
python -m leadcheck run <url> --proxy http://user:pass@host:port   # e.g. US residential
python -m leadcheck run <url> --vehicle "2026 Ford Bronco Sport"   # find THIS car (cards -> site search -> URL search)
python -m leadcheck run <url> --start-vdp <vehicle-url> --intercept  # DEV ONLY: test one known vehicle page
python -m leadcheck run <url> --message "Interested in availability."  # comment text (default: QA test note)
python -m leadcheck run <url> --no-block-assets                       # also load images/fonts (default skips them)
python -m leadcheck summary runs/<ts>/results.jsonl
pytest                                    # 60 tests: unit, real-site regressions, 22 mock sites, HAR replays
pytest -m live -v                         # LIVE sites with --intercept: payload checked, nothing reaches the CRM
pytest -m canary -v                       # LIVE sites, read-only drift check (dry run)
python -m leadcheck canary --sites-file sites.example.txt              # same, as a CLI with exit code 1 on drift
python -m leadcheck record <url> --vehicle "<car>" --har tests/har/x.har   # snapshot a real site for offline replay
```

Output goes to `runs/<timestamp>/`: `summary.md`, `summary.json`, `results.jsonl`, and a folder per site with screenshots, `trace.zip` (`playwright show-trace trace.zip`) and `result.json`.

Every `result.json` carries the per-URL verification report:

```json
{"status": "SUCCESS", "http_status": 200, "confirmation_id": "GQL-7781",
 "endpoint_url": "https://dealer.example/graphql", "ui_confirmation_text": "message sent! confirmation #gql-7781",
 "confidence": "high", "screenshot_path": "runs/.../09-after-submit.png"}
```
`status` is one of SUCCESS / FAILED / FALSE_POSITIVE / BLOCKED / TEST_MODE. `confidence` is high when the UI receipt **and** an accepted lead request were both seen, medium when only the UI receipt was seen.

## How it works

```
homepage ──► detect platform + dealer ZIP, close cookie/promo overlays
   │
   ▼  score every <a href>: +new inventory text/URL shapes, −used/specials/research
SRP (new inventory) ──► scroll for lazy cards, collect VDP links (VIN / year-make-model)
   │
   ▼  up to 3 vehicles (skip sold / no-form pages)
VDP ──► find lead form in page + iframes (incl. cross-origin) + shadow DOM, or click "Check Availability"/"ePrice"
   │    wait for hydration (skeleton → live form), fill ZIP gates with the dealer ZIP
   │
   ▼  map fields by name/id/placeholder/label; skip honeypots; type key-by-key
SUBMIT once ──► UI layer: new receipt text / thank-you URL
             └─► network layer: request containing our email → status, body, leadId
   │
   ▼
CONFIRMED │ FALSE_POSITIVE │ SUBMITTED_UNCONFIRMED │ BLOCKED_WAF │ BLOCKED_CAPTCHA │ FAILED_VALIDATION
FAILED_SERVER │ NO_CONFIRMATION │ NO_INVENTORY │ NO_VEHICLE │ VEHICLE_NOT_FOUND │ FORM_NOT_FOUND │ SUBMIT_FAILED │ ERROR
(test modes: DRY_RUN, INTERCEPTED)
```

| Module | Job |
|---|---|
| `leadcheck/config.py` | Lead data, every regex pattern, outcome codes |
| `leadcheck/browser.py` | Patchright → Playwright launch fallback chain, realistic context |
| `leadcheck/site_info.py` | Platform fingerprint, dealer ZIP (JSON-LD → microdata → address) |
| `leadcheck/navigation.py` | Link scoring, VDP detection, overlays, WAF detection, lazy loading |
| `leadcheck/forms.py` | Form discovery (frames + shadow DOM), CTA clicks, field classification and filling |
| `leadcheck/verify.py` | Single submit, receipt detection, CAPTCHA/validation/server-error detection |
| `leadcheck/runner.py` | Orchestrates one site, logs stages, saves evidence |
| `leadcheck/report.py` | Results table, funnel, summary metrics |

## Real sites used for development

| Site | Platform | Requested car | Lead button |
|---|---|---|---|
| https://www.luterileyhonda.com | Dealer.com | 2026 Honda Ridgeline RTL Truck Crew Cab | Get More Information |
| https://www.beachford.com | DealerOn | 2026 Ford Bronco Sport | Confirm Availability → Get Quote |

```bash
# safe: find each requested car the way a shopper would, nothing reaches the dealers
python -m leadcheck run --sites-file sites.example.txt --intercept --headed
# one site at a time
python -m leadcheck run https://www.luterileyhonda.com --vehicle "2026 Honda Ridgeline RTL Truck Crew Cab" --intercept --headed
python -m leadcheck run https://www.beachford.com --vehicle "2026 Ford Bronco Sport" --intercept --headed
```

How `--vehicle` finds the car: (1) cards already on the new-inventory page → (2) the site's own search box (typed + Enter, opening a collapsed search first) → (3) keyword URL parameters (`?search=`, `?q=`, `?keyword=`, best effort). Matching needs the **year and model** ("2026" + "Ridgeline"); trim words only rank results, and only the best-matching group is used, so "Bronco Sport" never falls back to a plain "Bronco". If the car isn't found, the result is `VEHICLE_NOT_FOUND` and **nothing is submitted**; the tool never substitutes another car. Without `--vehicle` it picks any new vehicle, as the brief requires.

## Latency

Real dealer pages never go "network idle" (analytics, chat), so the tool now waits for the thing it needs (vehicle links, the form) instead of for silence. On the never-idle mock: **36.4 s → 12.9 s (−65%)**; quiet mocks 12–14 s → 8–9 s. Details and trade-offs: [`docs/09`](docs/09_CHECKPOINTS_AND_LATENCY.md).

## Results

### Offline mock dealer sites
16 local sites, each reproducing a real blocker (incl. cross-origin iframes, formless GraphQL widgets, hydration skeletons, ZIP gates and fake "thank you" pages). **9/16 confirmed: exactly the 9 that should, all high confidence, 0 false confirmations.** The other 7 were correctly reported: CAPTCHA, WAF, server error, no inventory, silent submit, and **2 fake successes caught as `FALSE_POSITIVE`**. 35 automated tests pass. Details: [`docs/05_SITES.md`](docs/05_SITES.md).

### Live dealership sites
> _To fill in after live runs: paste `runs/<timestamp>/summary.md` here._

| # | Dealer | Platform | Outcome |
|---|---|---|---|
| | | | |

## Blockers: what broke, what I tried, how I checked

**1. Full Name field filled with "Lead" (found by my test suite)**
- *What broke:* on the iframe-modal mock, the lead arrived with `fullName = "Lead"`.
- *Why:* the last-name rule matched the substring `lname` inside `fu`**`lName`**.
- *What I tried:* checked full-name patterns before first/last, and anchored `fname`/`lname` so they can't match mid-word.
- *How I checked:* the e2e test asserts the server received `fullName == "Test Lead"`, plus a regression unit test.

**2. Stealth browser couldn't download its Chromium in my build environment**
- *What broke:* `patchright install chromium` was blocked by the sandbox network.
- *What I tried:* launch Patchright with the installed Google Chrome (`channel="chrome"`), then fall back to Playwright.
- *How I checked:* `result.json` records `engine` for every run (`patchright/chrome` here).

**3. Fingerprint mismatch found by my own `doctor` command**
- *What broke:* the user agent said Windows while `navigator.platform` said Linux. Fingerprinting scripts (Akamai, DataDome) flag that inconsistency.
- *What I tried:* build the user agent's OS from the real OS, and add a mismatch check to `doctor`.
- *How I checked:* `doctor` now shows matching values and no mismatch flag.

**4. The tool froze after a thank-you redirect (found by the test suite)**
- *What broke:* after adding response-body checks, the `required_extras` mock (which redirects to `/thank-you/`) hung forever.
- *What I tried:* bisected by disabling one listener at a time. `post_data` was a plain local read, so not the cause. The hang was `response.text()`: after a navigation, Chrome discards the old page's response bodies and the call never returns.
- *Fix and check:* skip the body read when the page has navigated (the status code is still recorded); check the URL before reading the DOM; added `pytest-timeout` so a hang fails a test instead of stalling the suite. The mock now passes in about 10 s.

**5. _Live blocker: fill in from real runs._**
- *What broke:*
- *What I tried next:*
- *How I checked the result:*

## Documentation

| Doc | What's in it |
|---|---|
| [01 Requirements](docs/01_REQUIREMENTS.md) | Brief, interpretations, requirement → code → test traceability |
| [02 Tools](docs/02_TOOLS.md) | Runtime stack, build-time AI, what I rejected and why |
| [03 Edge cases](docs/03_EDGE_CASES.md) | 40+ blockers by phase, how each is handled, test coverage, live blocker log |
| [04 Testing](docs/04_TESTING.md) | Step-by-step: unit → mock e2e → live dry run → live batch → manual evidence check |
| [05 Sites](docs/05_SITES.md) | Mock site results and the live site log |
| [06 Metrics](docs/06_METRICS.md) | Confirmed rate, false-confirmation rate, funnel, platform coverage |
| [07 Prompting](docs/07_PROMPTING.md) | How I used AI at build time, the prompt log, and where I overrode it |
| [08 Gap analysis](docs/08_GAP_ANALYSIS.md) | 2026 failure-point checklist: what was already covered, what I added, what I didn't do and why |
| [09 Checkpoints & latency](docs/09_CHECKPOINTS_AND_LATENCY.md) | 6-checkpoint audit, real test vehicles, before/after latency, good/bad |
| [10 Test strategy](docs/10_TEST_STRATEGY.md) | Mock pyramid + live intercept + HAR record/replay + nightly canary: when to run what |

## Why no LLM at runtime?

The brief prefers it, and it's the better design here. Rules are free to run, fast, repeatable, need no API keys from the reviewer, and every decision can be traced to a line of code and a test. Dealer sites run on a handful of platforms, so the structure is regular enough that heuristics cover most of it.
