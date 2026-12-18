# 05 · Sites tested

## Offline mock sites (automated, repeatable)

Defined in `tests/mock_sites.py`. Results from `python -m leadcheck run --sites-file <mocks>` on 2026-12-16 (16 sites, after the gap-analysis round):

| # | Mock site | Outcome | Confidence | Lead HTTP | Detail | Secs |
|---|---|---|---|---|---|---|
| 1 | basic | CONFIRMED | high | 200 | "thank you! we received your request." (leadId L-1001) | 13.4 |
| 2 | modal_iframe | CONFIRMED | high | 200 | "your request has been submitted successfully." | 13.2 |
| 3 | shadow_react | CONFIRMED | high | 200 | "thanks! your inquiry was received." | 10.3 |
| 4 | captcha | BLOCKED_CAPTCHA | - | - | "please verify you are human" | 13.5 |
| 5 | false_positive | FAILED_SERVER | - | 500 | lead request rejected (500) | 16.9 |
| 6 | sold_first | CONFIRMED | high | 200 | first VDP had no form; second confirmed | 13.7 |
| 7 | required_extras | CONFIRMED | high | 200 | thank-you page redirect | 9.7 |
| 8 | no_inventory | NO_INVENTORY | - | - | no new-inventory link or platform default | 7.3 |
| 9 | silent | SUBMITTED_UNCONFIRMED | - | 200 | accepted, form disappeared, no receipt | 18.7 |
| 10 | waf | BLOCKED_WAF | - | - | HTTP 403 | 1.5 |
| 11 | cross_origin | CONFIRMED | high | 200 | receipt inside a cross-origin iframe | 16.4 |
| 12 | formless_graphql | CONFIRMED | high | 200 | GraphQL, confirmation `GQL-7781`, VIN preserved | 9.9 |
| 13 | fake_success | **FALSE_POSITIVE** | - | 500 | UI said thank you; API returned 500 | 13.1 |
| 14 | fake_success_gql | **FALSE_POSITIVE** | - | 200 | UI said thanks; GraphQL body had errors | 10.2 |
| 15 | hydration | CONFIRMED | high | 200 | skeleton swapped for live form | 14.9 |
| 16 | zip_modal | CONFIRMED | high | 200 | ZIP gate filled with dealer ZIP | 15.0 |

**9/16 confirmed: exactly the 9 that should, all high confidence, 0 false confirmations, 2 fake successes caught.** Average 12.4 s per site.

Earlier round (2026-12-15, first 10 mocks): 5/10 confirmed, 0 false confirmations. The 36 s `no_inventory` run led to a fix (skip 404 fallbacks); now 7.3 s.

## Live dealership sites

### Development sites (checked 2026-12-16)

These two are for building and debugging. Matt's 10 evaluation sites will be different, so the rules must generalize, not fit these two.

| Site | Platform | ZIP | New-inventory link the tool picks | What I observed (read-only, no submissions) |
|---|---|---|---|---|
| https://www.luterileyhonda.com (Lute Riley Honda, Richardson TX) | Dealer.com (footer logo, `pictures.dealer.com`, providerID `DDC`) | 75080 (address text) | `/new-inventory/index.htm` ("New Vehicles", score 100) | Raw HTML of the inventory page has **no vehicle links**, only "---" placeholders: cards are rendered by JavaScript. Menu has traps: "New Specials", "New Vehicle Specials", "Vehicles Under $22K", model pages like `/new-honda/accord.htm` |
| https://www.beachford.com (Beach Ford, Virginia Beach VA) | DealerOn (footer "Copyright © 2026 by DealerOn") | 23452 (address text) | `/searchnew.html` ("Search Inventory", score 50) | Inventory page HTML shows only skeleton placeholders (JS-rendered). **Two menu links both say "Search Inventory"** (new and used); only the URL tells them apart. Price form is an ePrice modal with a **"Get Quote"** button. A broken link `/new/Ford/$item.windowStickerUrl` (unfilled template) is in the page |

Changes made from these observations:
- Added `(request|get) (a )?quote` to the CTA patterns (Beach Ford's ePrice modal).
- Added `tests/test_real_sites.py`: both real menus as regression tests (inventory pick, identical "Search Inventory" texts, ZIPs, platform fingerprints).
- Both sites are in `sites.example.txt`.

Not yet run live: this build workspace can't reach dealer sites. Next step on your machine:
`python -m leadcheck run --sites-file sites.example.txt --intercept --headed`

How I chose them:
1. Searched for franchise dealers in different states and brands.
2. Ran `python -m leadcheck detect <url>` (read-only) to record the platform.
3. Picked a spread across platforms so one platform's quirks can't dominate the result.

Run `--intercept` first on each site (nothing reaches the dealer), then one real run.

| # | Date | Dealer homepage | Platform | Intercept result | Live outcome | Confidence | Evidence checked by eye? | Notes |
|---|---|---|---|---|---|---|---|---|
| 1 | | | | | | | | |
| 2 | | | | | | | | |
| 3 | | | | | | | | |
| 4 | | | | | | | | |
| 5 | | | | | | | | |
| 6 | | | | | | | | |
| 7 | | | | | | | | |
| 8 | | | | | | | | |
| 9 | | | | | | | | |
| 10 | | | | | | | | |
| 11 | | | | | | | | |
| 12 | | | | | | | | |

**Live result:** __ / __ confirmed (target ≥ 5 / 10).
Copy the `summary.md` from your batch run below this line.
