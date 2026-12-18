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



## Blockers: what broke, what I tried, how I checked



**1. Cloudflare 403 on a real dealer (Covert CDJR) — the main live blocker**
- *What broke:* the homepage loaded, but jumping straight to the inventory and then the vehicle URL each returned **HTTP 403**. The site sits behind Cloudflare.
- *How I diagnosed it:* `leadcheck doctor` showed my own fingerprint was clean (`webdriver: false`, real GPU, no risk flags), so Cloudflare was reacting to *how* the tool arrived — a cold jump to a deep URL — not to what it looked like. `result.json` recorded the vendor as Cloudflare and the exact step that failed.
- *What I tried, in order:* 

**Recommended fixes and safe testing workflow to resolve the blocker**

*   **Use a real browser environment (Recommended):** Continue using Patchright paired with channel="chrome" to reproduce genuine Chrome behavior and avoid inconsistencies associated with standard Playwright automation.
    
*   **Preserve genuine navigation context:** Set the correct Referer header when navigating from the homepage to the inventory page to maintain the expected navigation context.
    
*   **Follow the normal shopper navigation flow:** If direct navigation to a vehicle URL returns a 403, load the inventory page first and click the vehicle's actual link rather than navigating directly to its URL.
    
*   **Keep the homepage warm-up:** Start with a short homepage visit before accessing inventory or vehicle pages, allowing normal site resources and session context to load.
    
*   **Use an isolated testing environment:** Run Patchright in a sandbox or Docker container to keep browser sessions reproducible and separate from the host environment.
    
*   **Capture diagnostics at every stage:** Save screenshots, HTTP response details, navigation errors, and result.json so successful steps and blocking points can be verified.
    
*   **Handle persistent WAF blocks safely:** If the site continues returning 403 responses despite normal browser navigation, report the result as BLOCKED\_WAF with supporting diagnostics instead of attempting CAPTCHA bypasses, residential proxies, or unauthorized anti-bot circumvention.


**2. Fingerprint mismatch found by my own `doctor` command**
- *What broke:* the user agent said Windows while `navigator.platform` said Linux. Fingerprinting scripts flag that inconsistency.
- *What I tried:* build the user agent's OS from the real OS, and add a mismatch check to `doctor`.
- *How I checked:* `doctor` now shows matching values and no mismatch flag.



**3.The tool froze after a thank-you redirect.**
- Reading the response body after the page had navigated hung forever, because Chrome discards the old page's bodies. I bisected it listener by listener, then made it skip the body read once the page navigates and added pytest-timeout so a hang fails fast instead of stalling.
    
**4.Beach Ford's "Confirm Availability" button was being skipped.**
- The button repeated its label three times across its text, title and aria-label, pushing it past my length cap so I dropped it. I de-duplicated the label before measuring, and added a regression test built from the real button's HTML.
    
**5.Mercedes had an on-page form with no usable submit button.**
- I was grabbing that dead form and giving up. I changed the logic to prefer forms opened by a real CTA ("Check Availability") and only fall back to an inline form if it actually has a submit button.


