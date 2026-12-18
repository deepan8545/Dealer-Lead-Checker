# 03 · Edge cases and blockers

Status key:
- **Tested**: reproduced in a mock site and covered by an automated test.
- **Handled**: code handles it, but no mock reproduces it yet. Confirm on live sites.
- **Reported**: detected and reported honestly; not worked around (by design).
- **Gap**: known not to work yet.

## Phase 1 · Access and anti-bot

| Edge case | Why it happens | How the tool handles it | Status |
|---|---|---|---|
| 403 / 429 / "Access Denied" bot wall | Akamai, Cloudflare, Imperva fingerprint headless browsers | Patchright + real Chrome + normal user agent; detects HTTP 403/429 and WAF page text → `BLOCKED_WAF` | Tested (`waf`) |
| Cloudflare "Just a moment…" interstitial | JS challenge that often clears on its own | Waits up to 3 × 4 s before declaring blocked | Handled |
| `HeadlessChrome` in the user agent | Default headless user agent gives away automation | Custom user agent built from the real browser version | Handled |
| Cookie / consent wall over the whole page | OneTrust, Cookiebot overlays intercept clicks | `dismiss_overlays` clicks Accept/Close inside fixed or modal containers | Tested (`modal_iframe`) |
| Promo pop-ups, chat widgets covering buttons | Gubagoo, CarNow, Podium, spin-to-win | Close buttons clicked; fixed chat widgets hidden; JS-click fallback if a click is intercepted | Handled |
| ZIP / location gate ("Enter your ZIP to see local inventory") | Geo-targeted inventory | `handle_location_modal` types the dealer ZIP into the gate and clicks Continue | Tested (`zip_modal`) |
| "Choose your store" selector for multi-store groups | Dealer groups | Not handled specifically; may end in `NO_INVENTORY` | Gap |
| UA says one OS, `navigator.platform` says another | Fingerprint inconsistency | UA OS built from the real OS; `leadcheck doctor` flags mismatches | Handled (found by `doctor`) |
| Behavioral timing checks | Bots type and click instantly | Randomized 35–90 ms per keystroke; hover before submit | Handled |
| Datacenter IP blocked | WAF IP reputation | `--proxy` (US residential recommended) | Handled (option) |

## Phase 2 · Navigation (homepage → SRP → VDP)

| Edge case | How the tool handles it | Status |
|---|---|---|
| "New" link hidden in a hover mega-menu | Reads every `<a href>` via `textContent`, including hidden menus, then navigates directly | Tested (`modal_iframe`) |
| Polluted links: "New Specials", "New Model Research", "Certified Pre-Owned" | Negative patterns subtract 80 points | Tested (`basic`, unit test) |
| Platform-specific URLs (`/new-inventory/index.htm`, `/new-vehicles/`, `/searchnew.aspx`) | Recognised by `NEW_HREF`; also tried as fallbacks per detected platform | Tested (unit test) |
| SRP renders cars after load (XHR/GraphQL, infinite scroll) | Scrolls 4 times and waits for network idle before collecting links | Tested (`modal_iframe`, 1.5 s delay) |
| Vehicle links found only in JSON-LD | `jsonld_vehicle_urls` adds them to the candidates | Handled |
| SRP mixes used and new cars | Excludes used/pre-owned/CPO URLs; prefers URLs containing "new" | Tested (unit test) |
| First vehicle is sold / in transit (no form) | Tries up to 3 VDPs | Tested (`sold_first`) |
| A **specific car** is requested but not on the first SRP page | `--vehicle`: site search box (opens collapsed search), then `?search=/q=/keyword=` | Tested (`target_search`) |
| Similar model names (Bronco vs Bronco Sport) | Year + model required; only the best-matching group is used | Tested (`target_visible`) |
| DealerOn URLs encode spaces as `+` (`Bronco+Sport`) | Normaliser splits on `+ - _ / %20` | Tested (real URL) |
| Requested car not in stock | `VEHICLE_NOT_FOUND`, nothing submitted, never a substitute | Tested (`target_missing`) |
| Search results on page 2+ of the SRP | Not paginated; relies on site search narrowing results | Gap |
| Site has no new inventory | Reports `NO_INVENTORY` instead of guessing | Tested (`no_inventory`) |
| Inventory on another domain (third-party SRP) | Links off the dealer's domain are penalised; may be missed | Gap |

## Phase 3 · Form discovery and filling

| Edge case | How the tool handles it | Status |
|---|---|---|
| Form hidden behind "Check Availability" / "Get ePrice" | CTA patterns tried in priority order; up to 2 clicks per pattern | Tested (`modal_iframe`) |
| Form inside an iframe (modal or third-party widget) | Searches every frame in `page.frames` | Tested (`modal_iframe`) |
| Form inside open shadow DOM | JS walker follows `shadowRoot`; Playwright locators pierce open shadow roots | Tested (`shadow_react`) |
| Lead form without a `<form>` tag (div-based React widget, `type=button`) | Walks up from the email input to the nearest container with ≥3 fields and a submit button | Tested (`formless_graphql`) |
| Hashed / unstable class names, inputs labelled only by `aria-label` | Fields matched semantically, never by class | Tested (`formless_graphql`) |
| Cross-origin iframe widget mounted by a CTA | Evaluates inside each frame; locators run in the frame | Tested (`cross_origin`) |
| Hydration race: disabled skeleton form swapped for the live form | `wait_for_stable_form`; re-finds the form if its node was replaced | Tested (`hydration`) |
| Hidden context fields (VIN, stock #, dealer id, CSRF) | Never touched, so they're sent as the site set them | Tested (`formless_graphql` asserts VIN in payload) |
| Newsletter or search box mistaken for the lead form | Needs ≥3 visible fields; scored by name, phone and submit presence | Handled |
| Single "Full Name" field | Classified as `full` → "Test Lead" | Tested (`modal_iframe`) |
| **`fullName` contains the substring `lname`** | Found by the `modal_iframe` test: it filled "Lead" into Full Name. Fixed by checking full-name patterns first and anchoring `lname`/`fname` | Tested (regression test) |
| React/Vue controlled inputs; submit disabled until typing | Types key by key, fires change/blur, waits up to 4 s for the button to enable | Tested (`shadow_react`) |
| Honeypot fields | Never fills hidden, off-screen or `tabindex=-1` fields with honeypot-like names | Tested (`shadow_react` asserts it stays empty) |
| Phone masks / `maxlength=10` | Types `847-654-3210`, or digits when maxlength is 10; re-checks and falls back to digits | Tested (`required_extras`) |
| ZIP required | Dealer ZIP from JSON-LD → microdata → address text, on the homepage and again on the VDP | Tested (`basic`, `shadow_react`) |
| Required dropdown / consent checkbox | Picks the first real option (Email if offered); ticks required or consent boxes | Tested (`required_extras`) |
| Required comment box | Fills a clear "test inquiry, please disregard" note | Handled |
| Multi-step forms (Next → more fields) | One follow-up fill and click if new empty fields appear | Handled |
| Closed shadow DOM | Not reachable by design | Gap |
| Test-drive forms needing date/time pickers | Lower-priority CTA; required date fields are listed as unfilled | Gap |

## Phase 4 · Submit and verify

| Edge case | How the tool handles it | Status |
|---|---|---|
| Inline AJAX confirmation (no URL change) | Compares visible text before and after submit, across all frames and shadow roots | Tested (`basic`, `shadow_react`) |
| Confirmation inside the iframe | Same comparison, per frame | Tested (`modal_iframe`) |
| Redirect to a thank-you page | URL change matching `thank|confirmation|success` | Tested (`required_extras`) |
| **False positive:** "Thank you for visiting" already on the page | Only *new* text counts; marketing "thank you for visiting/choosing" excluded | Tested (`false_positive`, unit test) |
| Lead API returns 4xx/5xx | `FAILED_SERVER` (or `BLOCKED_WAF` for 403/429) | Tested (`false_positive`) |
| POST accepted but no message shown | `SUBMITTED_UNCONFIRMED`, not counted as success | Tested (`silent`) |
| Visible CAPTCHA after submit | `BLOCKED_CAPTCHA` (challenge iframe or "verify you are human" text) | Tested (`captcha`) |
| Invisible reCAPTCHA v3 rejects silently | Shows up as `SUBMITTED_UNCONFIRMED` or `NO_CONFIRMATION` | Reported |
| HTML5 validation blocks submit | `checkValidity()` → `FAILED_VALIDATION` with the field names | Handled |
| Inline error text ("is required", "invalid") | `FAILED_VALIDATION` with the message | Handled |
| Duplicate-lead rejection by the dealer CRM | Usually invisible; appears as unconfirmed | Reported |
| Analytics/chat POSTs mistaken for the lead POST | The lead request is the one whose body contains our email (raw, URL-encoded or JSON-escaped) | Tested (unit + e2e `endpoint_url`) |
| **Fake success:** UI says "Thank you" but the lead API failed | Dual-layer check → `FALSE_POSITIVE` | Tested (`fake_success`) |
| GraphQL `200 OK` with an `errors` body (e.g. CRM dedupe) | Response body parsed → `FALSE_POSITIVE` | Tested (`fake_success_gql`) |
| Confirmation / lead ID | Searched in the JSON response, then `Confirmation #…` in the receipt text | Tested (`formless_graphql`, `basic`) |
| `aria-invalid="true"` errors from framework forms | Checked with native validity | Handled |

## Live blockers log (fill in from real runs)

| Date | Site | Stage | What happened | What I tried | Result |
|---|---|---|---|---|---|
| 2026-12-16 | luterileyhonda.com (Dealer.com) | inventory | Fetching the inventory page without a browser returned only "---" placeholders: zero vehicle links. Cards load via JavaScript | This is why the tool drives a real browser and scrolls/waits before collecting links (`load_lazy_content`) | Confirms the predicted blocker. Live browser run pending |
| 2026-12-16 | beachford.com (DealerOn) | inventory | Skeleton placeholders only, same as above. Two menu links share the text "Search Inventory" (new and used) | Checked the scorer against the real menu: URL `searchnew` +40, `searchused` −80 | Picks `/searchnew.html`. Saved as a regression test |
| 2026-12-16 | beachford.com (DealerOn) | form | Price form opens as an ePrice modal whose button reads "Get Quote", not covered by the CTA patterns | Added `(request\|get) (a )?quote` | Unit test added. Live check pending |
| | | | | | |
