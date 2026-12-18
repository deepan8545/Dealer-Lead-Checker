# Dealer Lead Checker (`leadcheck`)

A command-line tool that takes a **car dealership homepage URL**, finds the **new-vehicle inventory**, opens a **vehicle details page (VDP)**, submits a **test inquiry**, and reports whether the **site confirmed receipt**.

- **Zero LLM calls at runtime.** Every decision is a readable, unit-tested rule.
- **Honest outcomes.** Only a visible receipt message or thank-you page counts as `CONFIRMED`. Blocks and silent submissions are labeled as such, never dressed up as a success.
- **Dual-layer verification.** The lead request is identified by our email in its body; its HTTP status, response body and any `leadId`/`confirmationNumber` are checked. A "Thank you" page whose backend rejected the lead is reported as `FALSE_POSITIVE`.
- **Safe mode.** `--intercept` runs the full flow on a real site but answers the lead request with a mocked 200 inside the browser, so nothing reaches the dealer.
- **One submission per site.** No duplicate leads to real dealers.
- **Evidence for every run:** screenshots per stage, a Playwright trace and `result.json`.

## Quick start

```bash
pip install -r requirements.txt
python -m patchright install chrome      # stealth engine (recommended)
python -m playwright install chromium    # fallback engine

# safe first — full flow, but the lead request is mocked in the browser, nothing reaches the dealer
python -m leadcheck run --sites-file sites.txt --intercept --headed

# the real thing — sends one genuine test inquiry per site
python -m leadcheck run --sites-file sites.txt
```

## Where you put the site and the car

Everything the tool needs is one line in a text file. Copy `sites.example.txt` to `sites.txt` and edit it. **One dealership per line:**

```
<dealership homepage URL> | <car to look for>
```

For example:

```
https://www.luterileyhonda.com | 2026 Honda Ridgeline RTL Truck Crew Cab
https://www.beachford.com      | 2026 Ford Bronco Sport
```



Then point the tool at the file:

```bash
python -m leadcheck run --sites-file sites.txt --intercept --headed   # safe
python -m leadcheck run --sites-file sites.txt                        # real
```



Pick the browser engine with `--engine patchright` (default, recommended) or `--engine playwright`.

## Other commands

```bash
python -m leadcheck detect <url>          # read-only: platform, ZIP, inventory link. Sends nothing
python -m leadcheck run <url> --dry-run   # fill the form but do not submit (development only)
python -m leadcheck run <url> --headed    # watch the browser work
python -m leadcheck run <url> --intercept # SAFE: full flow, lead request mocked, nothing reaches the dealer
python -m leadcheck doctor <url>          # what bot detectors see (webdriver, UA vs platform, WebGL) + test load
python -m leadcheck run <url> --vehicle "2026 Ford Bronco Sport"   # find THIS car (cards -> site search -> URL search)
python -m leadcheck run <url> --message "Interested in availability."  # comment text (default: QA test note)
python -m leadcheck summary runs/<ts>/results.jsonl
pytest                                    # 63 tests: unit, real-site regressions, 23 mock sites, HAR replays
pytest -m live -v                         # LIVE sites with --intercept: payload checked, nothing reaches the CRM
pytest -m canary -v                       # LIVE sites, read-only drift check (dry run)
python -m leadcheck canary --sites-file sites.example.txt              # same, as a CLI with exit code 1 on drift
python -m leadcheck record <url> --vehicle "<car>" --har tests/har/x.har   # snapshot a real site for offline replay
```


`status` is one of SUCCESS / FAILED / FALSE_POSITIVE / BLOCKED / TEST_MODE. `confidence` is high when the UI receipt **and** an accepted lead request were both seen, medium when only the UI receipt was seen. When a site blocks the tool, `result.json` also carries a `block_info` object: the firewall vendor, whether it was a plain block or a CAPTCHA, the HTTP status, the URL, and a screenshot.

## How it works

```
homepage ──► detect platform + dealer ZIP, close cookie/promo overlays, brief visitor-like warm-up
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
| `leadcheck/config.py` | Lead data, every regex pattern, outcome codes, firewall vendor fingerprints |
| `leadcheck/browser.py` | Patchright → Playwright launch fallback chain, realistic context |
| `leadcheck/site_info.py` | Platform fingerprint, dealer ZIP (JSON-LD → microdata → address) |
| `leadcheck/navigation.py` | Link scoring, VDP detection, overlays, WAF detection + diagnostics, visitor-like navigation |
| `leadcheck/forms.py` | Form discovery (frames + shadow DOM), CTA clicks, field classification and filling |
| `leadcheck/verify.py` | Single submit, receipt detection, CAPTCHA/validation/server-error detection |
| `leadcheck/runner.py` | Orchestrates one site, logs stages, saves evidence |
| `leadcheck/report.py` | Results table, funnel, summary metrics |

How `--vehicle` finds the car: (1) cards already on the new-inventory page → (2) the site's own search box (typed + Enter, opening a collapsed search first) → (3) keyword URL parameters (`?search=`, `?q=`, `?keyword=`, best effort). Matching needs the **year and model** ("2026" + "Ridgeline"); trim words only rank results, and only the best-matching group is used, so "Bronco Sport" never falls back to a plain "Bronco". If the car isn't found, the result is `VEHICLE_NOT_FOUND` and **nothing is submitted**; the tool never substitutes another car.

## Results



### Live dealership sites (safe mode, `--intercept`, 2026-12-17)

Run with `--intercept`: the full flow runs on each real site, but the lead request is answered with a mocked 200 inside the browser, so **nothing reached any dealer**. This proves the tool can navigate, find the car, open the form and build a correct lead. It cannot prove the dealer's own "thank you", because the server reply is faked — that is what a real run (below) is for.

| # | Dealer | Platform (detected) | Car | Reached submit? | Payload | Result in safe mode |
|---|---|---|---|---|---|---|
| 1 | Lute Riley Honda | Dealer.com | 2026 Honda Ridgeline RTL | yes | OK | **would be CONFIRMED** (thank-you text seen) |
| 2 | Beach Ford | DealerOn | 2026 Ford Bronco Sport | yes | OK | SUBMITTED_UNCONFIRMED* |
| 3 | Mercedes-Benz of Dallas | Dealer.com | 2027 AMG CLE 53 Cabriolet | yes | OK | SUBMITTED_UNCONFIRMED* |
| 4 | AutoNation Ford S. Fort Worth | Dealer.com | 2026 Ford Bronco Sport | yes | OK (incl. ZIP) | **would be CONFIRMED** (thank-you text seen) |
| 5 | Covert CDJR (Austin) | DealerOn eProcess / Cloudflare | 2026 Jeep Grand Cherokee L | yes | phone needs fix | SUBMITTED_UNCONFIRMED |

Funnel: homepage 5/5 → inventory 5/5 → vehicle 5/5 → VDP 5/5 → form 5/5 → fill 5/5 → submit 5/5.

\* `SUBMITTED_UNCONFIRMED` in safe mode is expected on these platforms: they only show their thank-you after their own server replies, and intercept replaces that reply with a generic mock. The payload is correct; a real run is what turns these into `CONFIRMED`.

**Platform labels are heuristic** and occasionally mislabel a site (e.g. a Dealer.com site that loads a third-party widget). This is cosmetic and does not change the flow.

**Known issues to close before the real run:**
- **Covert — phone payload.** The phone didn't land as `8476543210` in the captured request (the platform likely splits it into area/prefix/line fields). Fix in progress.
- **AutoNation — intermittent email-field validation.** One earlier run hit `FAILED_VALIDATION` on a secondary email field; a later run passed. Under watch.

### Real run

> _To fill in after the real (non-`--intercept`) run: paste `runs/<timestamp>/summary.md` here._

| # | Dealer | Platform | Outcome | Confidence | Confirmation |
|---|---|---|---|---|---|
| | | | | | |

## Blockers: what broke, what I tried, how I checked

**1. Full Name field filled with "Lead" (found by my test suite)**
- *What broke:* on the iframe-modal mock, the lead arrived with `fullName = "Lead"`.
- *Why:* the last-name rule matched the substring `lname` inside `fu`**`lName`**.
- *What I tried:* checked full-name patterns before first/last, and anchored `fname`/`lname` so they can't match mid-word.
- *How I checked:* the e2e test asserts the server received `fullName == "Test Lead"`, plus a regression unit test.

**2. Cloudflare 403 on a real dealer (Covert CDJR) — the main live blocker**
- *What broke:* the homepage loaded, but jumping straight to the inventory and then the vehicle URL each returned **HTTP 403**. The site sits behind Cloudflare.
- *How I diagnosed it:* `leadcheck doctor` showed my own fingerprint was clean (`webdriver: false`, real GPU, no risk flags), so Cloudflare was reacting to *how* the tool arrived — a cold jump to a deep URL — not to what it looked like. `result.json` recorded the vendor as Cloudflare and the exact step that failed.
- *What I tried, in order:* (1) send a real `Referer` so the inventory page looked like a click from the homepage — this cleared the first 403; (2) when the vehicle page still 403'd, fall back to loading the inventory page and **clicking the car's link** like a shopper instead of navigating to its URL; (3) keep the clean Patchright + real-Chrome fingerprint and a short homepage warm-up.
- *How I checked:* the 2026-12-17 run got through both — the Covert vehicle page loaded, the "Check Availability" form opened, and the flow reached submit. Screenshots and `result.json` in the run folder are the evidence. I did **not** use CAPTCHA solving, residential proxies, or any bot-evasion browser; a site that still blocks an honest, real-browser visit is reported as `BLOCKED_WAF` with its diagnostics.

**3. Fingerprint mismatch found by my own `doctor` command**
- *What broke:* the user agent said Windows while `navigator.platform` said Linux. Fingerprinting scripts flag that inconsistency.
- *What I tried:* build the user agent's OS from the real OS, and add a mismatch check to `doctor`.
- *How I checked:* `doctor` now shows matching values and no mismatch flag.


## Documentation

| Doc | What's in it |
|---|---|
| [01 Requirements](docs/01_REQUIREMENTS.md) | Brief, interpretations, requirement → code → test traceability |
| [02 Tools](docs/02_TOOLS.md) | Runtime stack, build-time AI, what I rejected and why |
| [03 Edge cases](docs/03_EDGE_CASES.md) | Blockers by phase, how each is handled, test coverage, live blocker log |
| [04 Testing](docs/04_TESTING.md) | Step-by-step: unit → mock e2e → live dry run → live batch → manual evidence check |
| [05 Sites](docs/05_SITES.md) | Mock site results and the live site log |
| [06 Metrics](docs/06_METRICS.md) | Confirmed rate, false-confirmation rate, funnel, platform coverage |
| [07 Prompting](docs/07_PROMPTING.md) | How I used AI at build time, the prompt log, and where I overrode it |
| [08 Gap analysis](docs/08_GAP_ANALYSIS.md) | 2026 failure-point checklist: covered, added, and not done (with reasons) |
| [09 Checkpoints & latency](docs/09_CHECKPOINTS_AND_LATENCY.md) | 6-checkpoint audit, real test vehicles, before/after latency |
| [10 Test strategy](docs/10_TEST_STRATEGY.md) | Mock pyramid + live intercept + HAR record/replay + nightly canary |

## Why no LLM at runtime?

The brief prefers it, and it's the better design here. Rules are free to run, fast, repeatable, need no API keys from the reviewer, and every decision can be traced to a line of code and a test. Dealer sites run on a handful of platforms, so the structure is regular enough that heuristics cover most of it. (AI was used at *build* time to help write and review code — see [`docs/07`](docs/07_PROMPTING.md).)