# 09 · Six automation checkpoints, latency work, real-site test vehicles

## Real test vehicles (found 2026-12-16)

| Site | Platform | Vehicle | VDP URL shape |
|---|---|---|---|
| Lute Riley Honda | Dealer.com | 2026 Honda CR-V EX-L, VIN 2HKRS3H70TH333620 | `/new/Honda/2026-Honda-CR-V-a1233863ac18162841248f683dc69c70.htm` (hash, **no VIN** in the URL; the same car also appears under `/new-inventory/…`, `/exotic-new/…`, `/commercial-new/…`) |
| Beach Ford | DealerOn | 2026 Ford F-150 XLT, VIN 1FTFW3L8XTFB12916, In Stock | `/new-Virginia+Beach-2026-Ford-F+150-XLT-1FTFW3L8XTFB12916` (**VIN at the end**) |

Lead buttons seen by hand: Lute Riley **"Get More Information"**, Beach Ford **"Confirm Availability"** (form button "Get Quote"). Both URL shapes and button texts are regression tests in `tests/test_real_sites.py`.

## The 6 checkpoints: what was already there, what changed

| # | Checkpoint | Before this round | Now |
|---|---|---|---|
| 1 | ZIP early (State + ZIP regex) before leaving the homepage | ✅ JSON-LD → microdata → `ST 12345` text, re-checked on the VDP | unchanged |
| 1 | Clear overlays (cookie, promo, Podium/Gubagoo chat) | ✅ `dismiss_overlays` | unchanged |
| 2 | Score all `<a>` tags incl. collapsed menus; penalise used/certified/specials/service/commercial | ✅, but only `commercial-fleet` was penalised | ✅ plain **`commercial`** and **`fleet`** penalised (Dealer.com lists cars under `/commercial-new/`) |
| 2 | Navigate by `href` with `page.goto`, no hovering | ✅ | unchanged |
| 3 | Wait for real vehicle cards, not `domcontentloaded` | ⚠️ fixed 4× scroll + network-idle wait (slow, and blind to when cards actually appear) | ✅ **`wait_for_vehicle_links`** polls for VIN/VDP links every 0.4 s and returns the moment they render (scrolls every ~2 s if needed, max 15 s) |
| 3 | Open the VDP link, not a quick-lead popup on the SRP | ✅ always `goto(vdp_href)` | unchanged |
| 4 | Click a CTA only if no form is visible | ✅ | ✅ + **retries for ~5 s** when neither a form nor a CTA exists yet (hydrating VDPs) |
| 4 | Match inputs by name + id + placeholder + aria-label + label together; Full Name | ✅ | unchanged |
| 4 | Conditional fields: ZIP / message / TCPA consent only when required | ⚠️ any consent-looking box was ticked | ✅ required boxes, or terms/privacy acknowledgements, are ticked; **marketing/SMS opt-ins stay unticked** unless required. `--message` sets the comment text |
| 5 | Stealth browser, desktop viewport/UA, randomized delays between fields | ✅ Patchright, UA = real OS; randomized key delays | ✅ + **random 120–300 ms pause between fields**; new `botcheck` mock proves both engines pass `webdriver` / HeadlessChrome / UA-platform checks |
| 5 | Interact inside (cross-origin) iframes | ✅ per-frame evaluation | unchanged |
| 6 | Network + DOM verification | ✅ lead request (our email in body) + receipt text, `FALSE_POSITIVE` | ✅ receipt patterns now include **"a specialist will contact you"** (plural too) |
| 6 | Explicit failure states | ✅ | unchanged. Name mapping: `WAF_BLOCKED`=`BLOCKED_WAF`, `CAPTCHA_REQUIRED`=`BLOCKED_CAPTCHA`, `NO_INVENTORY_FOUND`=`NO_INVENTORY`, `FORM_VALIDATION_ERROR`=`FAILED_VALIDATION`, `UNCONFIRMED_SUBMIT`=`SUBMITTED_UNCONFIRMED` |

Deliberate difference from the checklist: optional comment boxes get `TEST LEAD - DO NOT CALL - AUTOMATED QA` (not "Interested in availability."), so dealer staff can tell it's a test. Use `--message "Interested in availability."` or `--no-qa-note` to change it.

## Latency

Real dealer pages **never go network-idle** (analytics beacons, chat widgets), so every "wait for network idle" ran to its timeout. The `chatty` mock reproduces that with a beacon every 400 ms, a skeleton SRP and a modal form.

| Mock site (same machine, single run) | Before | After | Change |
|---|---|---|---|
| chatty (never idle, like real sites) | 36.4 s | **12.9 s** | **−65%** |
| basic | 14.3 s | 8.3 s | −42% |
| modal_iframe | 12.4 s | 9.2 s | −26% |
| botcheck | 12.3 s | 7.8 s | −37% |

What changed, biggest win first:

1. **Wait for the thing, not for silence.** Post-navigation network-idle cap 5 s → 1.5 s; vehicle cards and forms are polled for instead (`wait_for_vehicle_links`, `_poll_for_form`), so the run moves on the moment they exist.
2. **CTA → form:** fixed 2.5 s sleep + 4 s idle wait replaced by polling every 0.4 s (max 6 s).
3. **Typing:** key delay 35–90 → 25–70 ms; long comment text is filled in one go (key timing matters on contact fields, not free text).
4. **After a receipt:** waits 1.5 s instead of 3 s for the lead response when no write request was seen at all.
5. **Batches:** one browser for the whole run, a fresh context per site (saves ~1–2 s browser start per site).
6. **Images, video, fonts are skipped** (`--no-block-assets` to load them). No effect on local mocks (they have none), but dealer pages carry megabytes of photos.

Costs I accepted: the random pauses between fields add ~1 s per run for bot safety; skipped images make screenshots plainer (text and forms still visible).

## Good / bad (honest)

**Good**
- Both real sites' structure is covered by rules *and* tests: menus, VDP URL shapes, button texts, ZIPs, platforms.
- Never-idle pages no longer cost ~5 s per navigation; a never-idle site run is 65% faster.
- Late-hydrating VDPs (form appears 2.5 s after load, no button) are now handled.
- Marketing/SMS opt-ins are no longer ticked on the dealer's behalf.

**Bad / still unproven**
- **Nothing here has run against the live sites yet.** This workspace can't reach them. First live run: `--intercept --headed` on your machine.
- Lowering the network-idle cap means pages that load content *without* rendering links or forms (e.g. a pricing widget) may be read before they finish. Covered for the things the tool needs, not for everything on the page.
- Skipping images could break a site that waits for an image to load before rendering cards (rare). If a live site shows `NO_VEHICLE`, retry with `--no-block-assets`.
- Beach Ford already got one manual test lead with the same email/phone; CRM de-duplication may suppress the tool's real lead there for 24–72 h.
