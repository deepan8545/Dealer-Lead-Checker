# 07 · How I used AI (prompting log)

**Rule I followed:** AI is a *build-time* tool. The shipped tool makes **zero LLM calls**. Every runtime decision is a rule in `config.py`, `navigation.py`, `forms.py` or `verify.py` that a reviewer can read and test.

## Approach

1. **Understand before building.** I asked what the reviewer actually expects, what "blocker" likely means, and how a principal engineer would frame success, before writing any code.
2. **Learn the domain.** I learned how dealer sites work (platforms, SRP/VDP, lead forms, ADF/CRM, BDC) so the heuristics would match real structures.
3. **State constraints first.** "Zero LLM calls at runtime" changed the architecture from "browser agent" to "deterministic heuristics". I made that constraint explicit in every build prompt.
4. **List edge cases before code.** I asked for every likely blocker by phase (access → navigation → form → verify) and turned each into a design rule and a mock-site test.
5. **Test, don't trust.** Every AI-written rule is pinned by a test. The test suite caught a real bug the AI introduced: `fullName` contains `lname`, so "Lead" was typed into the Full Name field.
6. **Iterate on evidence.** Live failures get investigated from screenshots, traces and `result.json`, then reproduced in a mock before any code changes.

## Prompt log (in order)

| # | My prompt (summarised) | What I got / decided |
|---|---|---|
| 1 | Pasted the assessment email: "What is his expectation and how can I work on it?" | The real test is debugging a coding agent's blocker; the likely blocker is JS rendering / bot protection; plan + timeline |
| 2 | "How to think like a principal consultant and also as a dev, and see what is working" | Define success up front, segment by platform, instrument stages, funnel metrics, the improvement loop |
| 3 | "What are the new techs… including deployment like Supabase, Vercel… add more" | Stack options; decided hosting isn't scored, CLI first, Vercel unsuitable for Playwright |
| 4 | "What are the latest tools to deploy with zero code?" | Zero-code *deployment* is fine; zero-code *automation logic* breaks the rules. Chose a GitHub Actions run button + Docker |
| 5 | "What about Playwright?" | Playwright is the engine; codegen/MCP for exploration only, never at runtime |
| 6 | Shared my resume: "Do I need my coding skills here?" | Mapped my DevOps/observability/eval skills to the task; gap = browser automation; risk = reaching for agents |
| 7 | "What other observability can I use that's not in my resume?" | OpenTelemetry, Jaeger/Tempo, Checkly; kept scope small (traces + JSON logs + funnel) |
| 8 | "Arize Phoenix?" | LLM-observability tool; not relevant to a zero-LLM tool. Saved for my AI projects |
| 9 | "Research GitHub: has anyone built this?" | Found inventory scrapers (per-platform spiders, JSON-LD extraction) but nothing for lead submission + verification. Borrowed the platform-detect → JSON-LD → HTML-fallback idea |
| 10 | "Explain the domain: what's a dealership page and the inquiry form?" | Learned SRP/VDP/VIN, CTA-gated forms, ADF/XML → CRM → BDC, what "confirmed receipt" looks like |
| 11 | "How do I do the submit + confirm part?" | 6-step design: open → find (frames) → fill → listen to network → submit once → verify; honest outcome labels |
| 12 | "Can I build with Claude here and take it to VS Code?" | Build and test offline here; run live in VS Code + Claude Code (this workspace can't reach dealer sites) |
| 13 | "Keep the zero-LLM tool list in mind, find all edge cases, build, test it, and document requirements/tests/sites/metrics/prompting/tools separately" | This repo: CLI, 10 mock sites, 23 tests, docs 01–07 |
| 14 | Architecture review: database? caching? latency vs cost? is it a success? where will it break? what are we trading? | No DB yet (JSONL is enough); cache site profiles later, never verification; free speed wins first; mocks pass, live unproven; list of further questions |
| 16 | "Pull two real car dealer sites so we can build from there" | Lute Riley Honda (Dealer.com) and Beach Ford (DealerOn); both inventory pages are JS-rendered (the predicted blocker); real menus became regression tests; added "Get Quote" CTA |
| 17 | Described my own manual clicks on both sites ("Get More Information", "Confirm Availability") | Confirmed both match the CTA rules; added as tests; flagged CRM de-dupe risk from my manual Beach Ford lead |
| 18 | 6 automation checkpoints + "use a real latest vehicle, tell me good/bad, did latency improve, give commands" | Audit (doc 09): wait-for-cards, VDP form retry, consent rules, field pacing, `commercial` penalty, specialist wording; `--start-vdp`, `--message`, asset blocking, browser reuse; never-idle mock 36.4 s → 12.9 s |
| 19 | "It has to go to this car (2026 Honda Ridgeline RTL / 2026 Ford Bronco Sport) by looking it up in the search" | `--vehicle`: cards → site search box → URL search; year+model required, best-match group only (Bronco Sport never falls back to Bronco); `VEHICLE_NOT_FOUND` instead of substituting; per-site car names in the sites file; 3 new mocks |
| 20 | "Keep the 3-layer mock suite, add live intercept runs, HAR record/replay and a nightly read-only canary, before I go full testing" | Field-by-field payload checks (`payload_ok`), `pytest -m live`; `leadcheck record` (intercept-only) + offline replays in every `pytest` (proved with the server shut down); `leadcheck canary` + `pytest -m canary` + nightly workflow; doc 10 |
| 15 | A role prompt with a 2026 failure-point checklist (anti-bot, isolated DOMs, hydration, formless widgets, dual-layer verification, 4 testing stages), plus: **"confirm what's already done, don't redo it, only build the missing parts"** | Gap analysis first (doc 08), then dual-layer verification + `FALSE_POSITIVE`, report fields, hydration wait, ZIP gate, `--intercept`, `doctor`, `--proxy`, 6 new mocks |

## Prompt patterns that worked

**Constraint-first build prompt**
> Build a Python CLI that takes only a dealership homepage URL. No LLM calls at runtime: use regex/DOM heuristics only. One submission per site. Report one of these outcome codes: … Every heuristic must be a pure function with a unit test.

**Edge-case elicitation**
> List every blocker you expect, grouped by phase (access, navigation, form, verification). For each: why it happens, how to detect it deterministically, how to handle or report it, and how to reproduce it in a local mock site.

**Test-first fixture prompt**
> Create a local mock dealer site that reproduces <blocker>. Write the e2e test asserting the outcome code the tool MUST report. Then change the code until it passes without breaking the other mocks.

**Gap-analysis prompt (stops the agent from rebuilding working code)**
> Here is a checklist of failure points. Before changing anything, list which items the current code already handles (with file/function and the test that proves it), which are missing, and which you will deliberately not do and why. Then only build the missing ones, each with a mock that reproduces it.

**Debugging prompt (for live failures, in Claude Code)**
> Run `python -m leadcheck run <url> --headed`. Read `runs/<latest>/<site>/result.json` and the screenshots. Tell me which stage failed and why, citing the evidence. Propose the smallest rule change. Add a mock reproducing it first, then the fix, then run `pytest`.

**Honesty check prompt**
> For each CONFIRMED result, open 08-after-submit.png and confirm the receipt text is visible. List any result where the label and the screenshot disagree.

## Where I overrode or corrected the AI

- Rejected runtime AI agents and recorded per-site scripts (they break the brief's rules).
- Required `SUBMITTED_UNCONFIRMED` as its own outcome, so a 200 response without a visible receipt is never counted as a success.
- Required "one submit per site" so real dealers don't get duplicate leads.
- Caught the `fullName`/`lname` misclassification through the test suite and added a regression test.
- Asked for a gap analysis before more code, so working parts weren't rewritten.
- Kept "confirmed" defined by the site's visible receipt (Matt's wording), with the network layer used to *downgrade* fake successes rather than to *upgrade* silent ones.
- *(Add your own live-debugging decisions here as you go.)*
