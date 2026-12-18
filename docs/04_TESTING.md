# 04 · Testing: step by step

Testing happens in four layers. Each layer only runs once the one before it passes:

1. **Unit tests**: the pure rules (link scoring, VIN detection, ZIP, field mapping, receipt text, lead-request detection, confirmation IDs). Milliseconds, no browser.
2. **Mock-site end-to-end tests**: 16 local dealer sites, one per blocker, plus intercept and dry-run tests. About 7 minutes, offline, never sends real leads.
3. **Intercept runs on real sites** (`--intercept`): the full flow on a real dealer layout, but the lead request is caught in the browser and answered with a fake 200. **Nothing reaches the dealer.**
4. **Live runs**: real dealership sites. Each run sends **one real lead**, so do it deliberately.

## 0. Setup (once)

```bash
git clone <your-repo-url> dealer-lead-checker && cd dealer-lead-checker
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m patchright install chrome    # stealth engine with real Chrome (recommended)
python -m playwright install chromium  # fallback engine
```

## 1. Unit tests

```bash
pytest tests/test_heuristics.py -q
```
Expected: all pass in under a second.

## 2. Mock-site end-to-end tests

```bash
pytest tests/test_end_to_end.py -v
```
Expected outcomes, one per mock site:

| Mock site | Expected | Proves |
|---|---|---|
| basic | CONFIRMED | happy path, ZIP from JSON-LD |
| modal_iframe | CONFIRMED | cookie wall, mega-menu, lazy SRP, CTA modal, iframe, Full Name |
| shadow_react | CONFIRMED | shadow DOM, disabled submit, honeypot left empty |
| captcha | BLOCKED_CAPTCHA | CAPTCHA reported, not counted |
| false_positive | FAILED_SERVER | existing "thank you" + HTTP 500 is not a success |
| sold_first | CONFIRMED | falls back to the second vehicle |
| waf | BLOCKED_WAF | 403 bot wall reported |
| required_extras | CONFIRMED | select, consent box, 10-digit phone, thank-you redirect |
| no_inventory | NO_INVENTORY | doesn't guess |
| silent | SUBMITTED_UNCONFIRMED | accepted POST without a receipt is not counted |
| cross_origin | CONFIRMED | form in a cross-origin iframe mounted by a CTA |
| formless_graphql | CONFIRMED | no `<form>`, hashed classes, GraphQL, leadId captured, VIN preserved |
| fake_success | FALSE_POSITIVE | "Thank you" shown but the API returned 500 |
| fake_success_gql | FALSE_POSITIVE | "Thanks" shown but GraphQL 200 carried errors |
| hydration | CONFIRMED | disabled skeleton replaced by the live form |
| zip_modal | CONFIRMED | location gate needs the dealer ZIP first |

Plus `test_intercept_mode_never_reaches_the_crm` (basic + cross_origin) and `test_dry_run_never_submits`.

The suite sets `LEADCHECK_BROWSER_ARGS=--disable-features=LocalNetworkAccessChecks` so a `127.0.0.1` page may frame another local port for the cross-origin mock. Real runs never need it.

To **watch** the mocks in a browser:
```bash
python tests/mock_sites.py            # serves http://127.0.0.1:8765/<site>/
python -m leadcheck run http://127.0.0.1:8765/modal_iframe/ --headed
```

## 3. Live runs (real dealers)

### 3-0. The two development sites (start here)
```bash
python -m leadcheck detect --sites-file sites.example.txt
python -m leadcheck run --sites-file sites.example.txt --intercept --headed
```
`sites.example.txt` asks for a specific car on each site (`URL | car name`): Lute Riley → "2026 Honda Ridgeline RTL Truck Crew Cab", Beach Ford → "2026 Ford Bronco Sport". Expected: Lute Riley picks `/new-inventory/index.htm`, ZIP 75080, finds the Ridgeline (on the page or via its search box), button "Get More Information"; Beach Ford picks `/searchnew.html`, ZIP 23452, finds a Bronco **Sport** (never a plain Bronco), button "Confirm Availability". Check the `vehicle` lines in the terminal: they say how the car was found. If you see `VEHICLE_NOT_FOUND`, open the `vehicle-not-found` screenshot: the car may be sold, or the search box may need a new pattern. Both should end `INTERCEPTED (would be CONFIRMED)`. To test one known car, add `--start-vdp <vehicle URL>` (see README). If `NO_VEHICLE`, retry with `--no-block-assets`.

### 3a. Screen candidate sites (read-only, sends nothing)
```bash
python -m leadcheck detect https://www.dealer-one.com https://www.dealer-two.com
```
This prints the platform, the dealer ZIP and the new-inventory link the tool would use. Pick 12–15 sites spread across platforms (Dealer.com, DealerInspire, DealerOn, Dealer eProcess, DealerFire, unknown). Record them in `05_SITES.md`.

### 3a-2. Check the browser fingerprint
```bash
python -m leadcheck doctor https://www.dealer-one.com
```
This lists what bot detectors can see (`navigator.webdriver`, UA vs platform, WebGL, plugins) with risk flags, then test-loads the URL. Run it headed (`--headed`) on your laptop: headless in a VM shows a software WebGL renderer, which is a red flag.

### 3a-3. Intercept run (full flow, nothing reaches the dealer)
```bash
python -m leadcheck run https://www.dealer-one.com --intercept --headed
```
The outcome is `INTERCEPTED`, with `would be CONFIRMED/…` and a payload check: `{email, phone, name, vehicle_context}`. Use this to fix discovery and fill problems on real layouts **without spending real submissions**.

### 3b. Dry run one site with the browser visible (fills, does NOT submit)
```bash
python -m leadcheck run https://www.dealer-one.com --headed --dry-run
```
Watch it. Check that the right form is filled and nothing is filled twice or into the wrong field. Then open `runs/<timestamp>/<site>/06-filled.png`.

### 3c. One real submission
```bash
python -m leadcheck run https://www.dealer-one.com --headed
```

### 3d. Check the result yourself (don't trust the label blindly)
For each site in `runs/<timestamp>/<site>/`:
1. Open `screenshot_path` (after-submit screenshot). Is the receipt message really there?
2. Read `result.json` → `status`, `confidence`, `http_status`, `endpoint_url`, `confirmation_id`, `ui_confirmation_text`. `confidence: high` means the UI receipt **and** an accepted lead request were both seen.
3. If anything looks off: `playwright show-trace trace.zip` and step through the run.
4. If the label was wrong, it's a bug. Add a mock site that reproduces it (step 4).

### 3e. Batch run (the real benchmark)
```bash
python -m leadcheck run --sites-file sites.txt
cat runs/<timestamp>/summary.md
```
`sites.txt` takes one URL per line; `#` starts a comment. URLs are de-duplicated so no dealer is submitted twice.

## 4. The improvement loop

```
run batch → read summary.md funnel → pick the stage with the biggest drop
→ open that site's trace/screenshots → write a hypothesis
→ reproduce it in tests/mock_sites.py (new mock) → change ONE rule
→ pytest (all mocks still pass) → re-run only the failing live site
→ log it in 03_EDGE_CASES.md "Live blockers log"
```

Re-running a live site sends another lead. Prefer `--dry-run` until the form stage passes, then do one real submit.

## 5. Pre-submission checklist

- [ ] `pytest` all green
- [ ] Batch of ≥10 live sites run; `summary.md` copied into the README
- [ ] Every `CONFIRMED` checked by eye in `08-after-submit.png`
- [ ] At least one blocker written up (what broke → what I tried → how I checked)
- [ ] `grep -rn "^import\|^from" leadcheck/` shows no AI/LLM SDKs
