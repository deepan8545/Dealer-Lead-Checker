# 06 · Metrics

Every batch writes `runs/<timestamp>/summary.json` and `summary.md`. To rebuild them from a results file:

```bash
python -m leadcheck summary runs/<timestamp>/results.jsonl
```

## What's measured and why

| Metric | Definition | Why it matters | Target |
|---|---|---|---|
| **Confirmed rate** | sites with `CONFIRMED` ÷ sites run | The assessment's pass/fail number | ≥ 5 / 10 |
| **False-confirmation rate** | runs labeled `CONFIRMED` where the screenshot shows no receipt | Honesty. One wrong "success" is worse than an honest failure | 0 |
| **FALSE_POSITIVE count** | UI said "thank you" but the lead request was rejected | Caught automatically by dual-layer verification; these would have been wrongly counted before | reported, never counted |
| **High-confidence share** | `CONFIRMED` with `confidence: high` ÷ all `CONFIRMED` | Medium = UI only, lead request not observed. Worth a manual look | as high as possible |
| **Confirmation-ID capture rate** | `CONFIRMED` runs with a `confirmation_id` | Strongest proof the CRM accepted it | informational |
| **Funnel** | sites reaching each stage: homepage → inventory → vehicle → vdp → form → fill → submit → confirm | Shows *where* runs die, so I know what to fix next | biggest drop gets fixed first |
| **Outcome mix** | count per outcome code | Separates "blocked by the site" from "my bug" | more `CONFIRMED`, fewer `NO_*`/`ERROR` |
| **Platform coverage** | outcomes per detected platform | One platform failing everywhere = one fix with a big payoff | every major platform ≥ 1 confirmed |
| **Seconds per site** | wall-clock per run | Usability; spots wasted waits | < 60 s |
| **Mock-suite pass rate** | `pytest` results | Regression guard: a live fix must not break an earlier case | 100% |

## Reading the funnel

Example from the 16-site mock batch:

```
homepage=15  inventory=14  vehicle=14  vdp=14  form=14  fill=14  submit=14  confirm=9
```

- homepage 16 → 15: one 403 bot wall (`waf`). That's a site block, not a bug.
- inventory 15 → 14: one site with no new inventory.
- submit 14 → confirm 9: CAPTCHA, server 500, a silent form and **two fake successes**. All five are reported honestly.

On live sites, a large drop at **inventory** or **form** points to my heuristics (fixable). A drop at **homepage** or **confirm** with `BLOCKED_*` points to the site's defenses (report it, maybe try the stealth engine).

## Current numbers

| Run | Sites | Confirmed | False confirmations | Avg secs | Notes |
|---|---|---|---|---|---|
| Mock batch, 2026-12-15 | 10 | 5 | 0 | 11.5 | 5 is the maximum possible; the other 5 mocks are designed to fail |
| Mock batch, 2026-12-16 | 16 | 9 | 0 | 12.4 | 9 is the maximum possible; all 9 high confidence; 2 fake successes caught as FALSE_POSITIVE |
| Live batch #1 | | | | | |
| Live batch #2 (after fixes) | | | | | |
