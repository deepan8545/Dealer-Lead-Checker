# 10 · Test strategy: from mock sites to live dealers, without spamming sales teams

The 3-layer mock suite stays. Three real-world layers sit on top of it, each
safer than sending a real lead:

```
              ┌──────────────────────────────────────────┐
  release     │ real submissions (1 lead per site)       │  manual, deliberate
              ├──────────────────────────────────────────┤
  nightly     │ canary: live sites, dry run, no submit   │  leadcheck canary / pytest -m canary
              ├──────────────────────────────────────────┤
  pre-release │ live --intercept: lead caught in browser │  pytest -m live
              ├──────────────────────────────────────────┤
  every change│ HAR replays of real sites (offline)      │  pytest (default)
              │ 22 mock sites · real-site regressions    │
              │ unit rules                               │
              └──────────────────────────────────────────┘
```

## 1. Network-intercepted live runs (`--intercept`, `pytest -m live`)

The tool runs the real site end to end: homepage, inventory, the car (`--vehicle`), the real form, Submit. A `page.route` handler catches the request carrying our email **before it leaves the browser**, records the body and answers with a mocked `200 {"leadId":"LC-INTERCEPTED"}`.

The captured payload is checked **field by field** (JSON, form-encoded or multipart):

| Check | Passes when |
|---|---|
| name | values `Test` + `Lead`, or `Test Lead` |
| email | `test@gmail.com` exactly |
| phone | digits end in `8476543210` (`phone_as_sent` shows the format the site used) |
| zip | the dealer ZIP, **only if** the form had a ZIP field |
| vehicle_context | VIN / stock / vehicle id present (informational) |

`payload_ok` is true only if every required check passes. The detail line reads `would be CONFIRMED; payload OK (phone sent as '847-654-3210', zip 75080)` or `payload PROBLEMS: ['zip']`.

```bash
python -m leadcheck run --sites-file sites.example.txt --intercept --headed   # watch it
pytest -m live -v                                                             # as assertions
```

What it proves: real DOM, real widgets, real WAF behavior, correct payload assembly. What it can't prove: what the dealer's server would have answered (it never receives the request).

## 2. Record-and-replay HAR snapshots (`leadcheck record`, runs in every `pytest`)

```bash
python -m leadcheck record https://www.luterileyhonda.com \
  --vehicle "2026 Honda Ridgeline RTL Truck Crew Cab" --har tests/har/lute_riley.har
python -m leadcheck record https://www.beachford.com \
  --vehicle "2026 Ford Bronco Sport" --har tests/har/beach_ford.har
```

- Recording runs **in intercept mode**: the tool refuses to record without it, so no lead is sent while recording.
- Saves every document, script, iframe and API response (`update_content="embed"`) plus a manifest (`.json`): homepage, car, VDP chosen, date.
- `pytest` replays each manifest with `route_from_har(not_found="abort")`: anything not in the recording is aborted, so **a replay can never reach a live server**. It must reach `INTERCEPTED` with `payload_ok` and the same VDP as the recording.
- Proven here: `test_har_record_then_replay_with_server_down` records a mock site, shuts the server down, and replays successfully.

Caveats: recordings go stale (cars sell, templates change), so re-record when a replay fails *and* the canary also fails. HAR files contain the dealer's page content; keep them in a private repo. Images and fonts are skipped by default, which keeps files small.

## 3. Nightly read-only canary (`leadcheck canary`, `pytest -m canary`)

Full flow in **dry-run** mode (fills the form, never clicks Submit) on every site in the sites file, then six pass/fail checks:

1. homepage loaded (no WAF / bot wall)
2. new-inventory page resolved
3. a vehicle details page opened (the requested car, if `| car` is given)
4. dealer ZIP extracted
5. lead form found (inline or behind a CTA)
6. first/full name, email and phone filled

Exit code 1 if any site fails, so a scheduler alerts. `.github/workflows/canary.yml` runs it daily at 01:17 Central and uploads the screenshots. GitHub's datacenter IPs get blocked by WAFs more often than a home connection, so a `BLOCKED_WAF` there may be the runner, not drift.

## When to run what

| When | Command | Touches live sites? | Sends a lead? |
|---|---|---|---|
| Every code change | `pytest` | No (mocks + HAR replays) | No |
| Before a release / before Matt's evaluation | `pytest -m live` (or `run --intercept`) | Yes | **No** (caught in browser) |
| Nightly | `leadcheck canary --sites-file …` | Yes | **No** (dry run) |
| Final proof | `leadcheck run --sites-file …` | Yes | **Yes, one per site** |
