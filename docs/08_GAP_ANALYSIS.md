# 08 · Gap analysis against the 2026 failure-point checklist

I reviewed the tool against a stricter checklist: 2026 anti-bot defenses, isolated DOMs, hydration, formless widgets and dual-layer verification. Rule for this round: **don't rebuild what already works, only fill the gaps, and prove each gap closed with a mock and a test.**

## 1. Already covered before this round (unchanged)

| Checklist item | Where | Test |
|---|---|---|
| Search every frame (`page.frames`), not just the page HTML | `forms.find_lead_form` | `modal_iframe` |
| Open shadow DOM, including nested | `JS_PRELUDE.deep()` | `shadow_react` |
| Forms gated behind "Check Availability" / "Get e-Price" | `forms.open_lead_form` + `CTA_PATTERNS` | `modal_iframe` |
| Lazy-loaded inventory | `navigation.load_lazy_content` | `modal_iframe` |
| Forms without a `<form>` tag | climb from the email input to a container with ≥3 fields + submit | (now also `formless_graphql`) |
| Semantic field matching, no hashed classes | `classify_field` uses name/id/placeholder/aria-label/label | unit tests |
| Key-by-key typing + change/blur for React/Vue and input masks | `forms._type_into` | `shadow_react`, `required_extras` |
| Honeypots skipped; hidden context fields never touched | `classify_field` → `honeypot` / `skip` | `shadow_react` |
| Cookie banners / chat widgets | `navigation.dismiss_overlays` | `modal_iframe` |
| Stealth engine, no `HeadlessChrome` user agent | `browser.py` | — |
| CAPTCHA / WAF / validation / server-error detection | `verify.py`, `navigation.check_blocked` | `captcha`, `waf`, `false_positive` |
| "Thank you" already on the page can't fool it | before/after text diff | `false_positive` |
| Local synthetic harness (Stage 1) | `tests/mock_sites.py` | 10 mocks (now 16) |

## 2. Gaps closed in this round

| Gap | What I built | Proven by |
|---|---|---|
| **UI-only verification** (a fake "Thank you" with a failed backend counted as success) | **Dual-layer verification.** The lead request is identified by *our email* in the request body (so analytics/chat POSTs can't be mistaken for it). Its HTTP status and response body are checked; GraphQL `200` with `errors`, or `{"success": false}`, counts as rejected. New outcome **`FALSE_POSITIVE`**; new `confidence` = high (UI + accepted request) / medium (UI, request not seen) | `fake_success` (UI thanks + 500), `fake_success_gql` (UI thanks + 200 with errors) |
| No confirmation ID captured | `leadId`, `confirmationNumber`, `prospectId` … searched anywhere in the JSON response; fallback `Confirmation #…` in the receipt text | `formless_graphql` → `GQL-7781`; `basic` → `L-1001` |
| Report missing spec fields | Every `result.json` now has `status` (SUCCESS / FAILED / FALSE_POSITIVE / BLOCKED / TEST_MODE), `http_status`, `confirmation_id`, `endpoint_url`, `ui_confirmation_text`, `screenshot_path`, `confidence` | asserted in e2e tests |
| `aria-invalid` errors not detected | Checked alongside native `checkValidity()` | — |
| **Hydration race** (skeleton inputs filled before the live form mounts) | `wait_for_stable_form`: same field set on two polls and nothing disabled/loading; if the node was replaced, the form is found again | `hydration` (disabled skeleton swapped after 1.5 s) |
| **Cross-origin iframe widgets** | Already worked per frame; now proven against a real cross-origin frame | `cross_origin` (widget on a different origin, mounted by a CTA) |
| **Formless widget + GraphQL + hashed classes** | Already worked; now proven | `formless_graphql` (no `<form>`, aria-label only, `type=button`, hidden VIN preserved in the payload) |
| **Location / ZIP gate** blocking the site | `navigation.handle_location_modal` types the dealer ZIP into ZIP inputs inside fixed/dialog containers, then clicks Continue | `zip_modal` (inventory links appear only after a ZIP) |
| **No safe way to test on real dealer layouts** (Stage 2) | **`--intercept` mode.** `page.route` catches the request carrying our email, answers with a mocked `200 {"leadId":"LC-INTERCEPTED"}`, and records the payload (email, phone, name, vehicle context). Nothing reaches the dealer's CRM | `test_intercept_mode_never_reaches_the_crm` (incl. cross-origin) |
| No visibility into what bot detectors see | **`leadcheck doctor`** prints `navigator.webdriver`, UA, platform, plugins, WebGL renderer, timezone, plus risk flags; optionally test-loads URLs | run manually |
| Behavioral signals | Typing speed randomized per field (35–90 ms/key); hover before clicking submit | — |
| US residential routing | `--proxy http://user:pass@host:port` (credentials split correctly for Playwright) | — |
| Unmarked test leads | Empty comment boxes get `TEST LEAD - DO NOT CALL - AUTOMATED QA` (`--no-qa-note` turns it off) | `basic` asserts it |

## 3. Bugs found while closing the gaps

1. **User agent didn't match the platform.** `doctor` showed a Windows UA with `navigator.platform = "Linux x86_64"`. Fingerprinting scripts flag that mismatch. Fixed: the UA's OS now follows the real OS, and `doctor` flags any mismatch.
2. **Test harness only:** Chrome's Local Network Access checks blocked a `127.0.0.1` page from framing another local origin (`ERR_BLOCKED_BY_LOCAL_NETWORK_ACCESS_CHECKS`). Public dealer sites aren't affected, so the flag is set only by the test suite through `LEADCHECK_BROWSER_ARGS`, never in real runs.

3. **The tool froze after a thank-you redirect.** Reading the lead response body after the page navigated never returned (Chrome discards it). Found by the `required_extras` mock and bisected listener by listener. Fixed by skipping body reads after a navigation; `pytest-timeout` now fails a hung test instead of stalling the suite.

**Result after this round:** 35 tests pass; 16 mock sites, 9/16 confirmed (the 9 that should), all high confidence, 0 false confirmations, 2 fake successes caught.

## 4. Not done, and why

| Item | Decision |
|---|---|
| Solving CAPTCHAs / Turnstile | Out of scope and not appropriate for a test. Reported as `BLOCKED_CAPTCHA` |
| Buying residential proxies | `--proxy` is supported; the provider is the operator's choice |
| Closed shadow roots | Not reachable from page scripts by design. Would show as `FORM_NOT_FOUND` |
| SPA history-API navigation between VDPs | Not needed: the tool opens each VDP by URL and polls for forms instead of waiting on load events |
| Rewrite to async Playwright | The sync API is simpler to read and debug for one site at a time. Parallelism, if needed, is easier as 3–4 worker processes than an async rewrite |
| CRM dedupe-proof test data | The brief fixes the email and phone, so they can't be varied. Dedupe rejections are reported (`FALSE_POSITIVE` when the body says so, otherwise unconfirmed) |
| Stage 3: vendor demo/sandbox sites | I couldn't verify which DealerOn/DealerInspire/Dealer.com demo sites exist publicly. `--intercept` on real layouts covers the same need safely |
| Stage 4: verify ADF/XML ingestion in the CRM | Needs dealer CRM access. Out of reach for this test; the response confirmation ID is the closest observable proof |

## 5. Testing stages (how this maps to the checklist)

| Stage | In this repo |
|---|---|
| 1 · Local synthetic harness | `tests/mock_sites.py`: **16 mock sites**, including fake-success and cross-origin |
| 2 · Network interception on real layouts | `python -m leadcheck run <url> --intercept` |
| 3 · Platform demo / sandbox sites | Replaced by Stage 2 (see above) |
| 4 · Controlled canary run | `python -m leadcheck run --sites-file sites.txt`: one real, QA-tagged lead per site |
