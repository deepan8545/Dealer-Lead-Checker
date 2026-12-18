# 01 · Requirements

## The brief (from the hiring assessment)

1. Accept a dealership's **homepage URL** as input. Don't hard-code the homepage, inventory page or vehicle URL.
2. Find and open the **new-vehicle inventory** page.
3. Pick any vehicle and open its **details page**.
4. **Submit a test inquiry** from that page and **report whether the site confirmed receipt**.

Lead details: First `Test`, Last `Lead`, Phone `847-654-3210`, Email `test@gmail.com`, ZIP (if required) = the dealership's ZIP.

Evaluation: 10 dealership sites chosen by the reviewer. Target **≥ 5 confirmed submissions out of 10**, with **no manual steps** after entering each URL. A dry run, a filled form, or a manual submission doesn't count. Blocked or unconfirmed runs must be reported as such.

Constraints: a CLI is fine; no UI or hosting needed. AI may be used to *build* the tool, but **the tool itself should not be an AI agent**. Zero LLM calls at runtime preferred.

## How I interpreted it

| Term | Working definition used in the code |
|---|---|
| New-vehicle inventory page | Search results page (SRP) on the dealer's own domain that links to at least one vehicle details page |
| Vehicle details page (VDP) | Page for one vehicle (VIN or year-make-model slug in the URL), excluding used/CPO |
| Test inquiry | A lead form on (or opened from) the VDP that has an email field plus name and/or phone |
| **Confirmed receipt** | After submit, **new** visible text appears that reads as a receipt ("Thank you! We received your request") **or** the browser lands on a thank-you/confirmation URL, **and** the lead request was not rejected. A 2xx network response alone is *not* counted (`SUBMITTED_UNCONFIRMED`); a receipt whose lead request failed is `FALSE_POSITIVE` |
| Dealer ZIP | From schema.org JSON-LD `postalCode`, then microdata, then a `ST 12345` address in the page text |

## Requirement → implementation → verification

| # | Requirement | Implemented in | Verified by |
|---|---|---|---|
| R1 | Homepage URL is the only input | `cli.py` (`run URL…` / `--sites-file`) | every e2e test passes only the homepage URL |
| R2 | No hard-coded inventory/vehicle URLs | `navigation.py` link scoring; platform-default paths only as a fallback | `test_heuristics.py`, `basic`, `modal_iframe` mocks |
| R3 | Find new inventory, avoid used/specials/research | `NEW_TEXT`, `NEW_HREF`, `NOT_NEW` in `config.py` | `test_new_inventory_beats_used_specials_and_research` |
| R4 | Open a VDP, retry if it has no form | `runner.py` tries up to `--max-vehicles` (default 3) | `sold_first` mock |
| R5 | Fill the lead with the given details + dealer ZIP | `forms.py` `classify_field` / `fill_form`; `site_info.extract_zip` | field and ZIP unit tests; payload assertions in e2e |
| R6 | Actually submit (no dry run) | `verify.submit_and_verify` | lead POST recorded by mock server |
| R7 | Report whether the site confirmed | outcome codes in `config.py`; dual-layer check in `verify.py` | `false_positive`, `fake_success`, `fake_success_gql`, `silent`, `captcha`, `waf` mocks |
| R8 | No manual steps | headless by default, overlays auto-dismissed | full mock batch runs unattended |
| R9 | Zero LLM calls at runtime | regex + DOM heuristics only; no AI SDK in `requirements.txt` | `requirements.txt` has no AI SDK; `grep -rn "^import\|^from" leadcheck/` shows only stdlib, Playwright/Patchright and rich |
| R10 | Honest reporting | 15 explicit outcome codes; only `CONFIRMED` counts; `FALSE_POSITIVE` for UI-only successes | `summary.json` → `confirmed`, `target_met` |

## Extra rules I added

- **One submission per site.** The tool never clicks submit twice on a site (except one follow-up on a multi-step form) and de-duplicates URLs in the sites file. These are real dealers receiving real leads.
- **Never fill honeypots or hidden fields.** Filling them flags the lead as spam.
- **Comment boxes** get `TEST LEAD - DO NOT CALL - AUTOMATED QA` so dealer staff can see it's a test (`--no-qa-note` fills only required ones).
- **Evidence for every run:** screenshots per stage, a Playwright `trace.zip` and a `result.json`.

## Out of scope

- Solving or bypassing CAPTCHAs. They are reported as `BLOCKED_CAPTCHA`.
- Rotating residential proxies.
- Used-vehicle inquiries.
