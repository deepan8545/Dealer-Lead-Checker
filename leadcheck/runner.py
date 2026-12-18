"""One site, end to end: homepage -> SRP -> VDP -> form -> submit -> verify.

Every stage is logged with pass/fail, detail and timing so a batch of runs
can be turned into a funnel (see report.py). Safety rule: at most ONE
submit click per site, so a dealer never receives duplicate test leads.
"""
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from . import config as C
from . import navigation as nav
from .browser import BrowserSession
from .forms import fill_form, find_lead_form, open_lead_form, wait_for_stable_form
from .site_info import detect_platform, extract_zip, jsonld_vehicle_urls
from .verify import is_lead_body, submit_and_verify

STAGES = ["homepage", "inventory", "vehicle", "vdp", "form", "fill", "submit", "confirm"]


@dataclass
class SiteResult:
    input_url: str
    outcome: str = C.ERROR
    detail: str = ""
    platform: str = "unknown"
    dealer_zip: str = None
    zip_source: str = None
    inventory_url: str = None
    vdp_url: str = None
    vehicles_tried: int = 0
    engine: str = None
    stages: list = field(default_factory=list)
    filled: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)
    seconds: float = 0.0
    artifacts: str = None
    # Per-URL verification report (spec fields)
    status: str = "FAILED"            # SUCCESS / FAILED / FALSE_POSITIVE / BLOCKED / TEST_MODE
    http_status: int = None           # status of the lead request itself
    confirmation_id: str = None       # leadId / confirmationNumber from response or receipt text
    endpoint_url: str = None          # URL the lead was sent to
    ui_confirmation_text: str = None  # receipt text or thank-you URL
    confidence: str = None            # high = UI + accepted lead request, medium = UI only
    screenshot_path: str = None       # screenshot taken right after submit (or last one)
    payload_ok: bool = None           # --intercept: captured payload has name/email/phone(/zip)
    har: str = None                   # "record:<path>" / "replay:<path>" when HAR mode was used
    vehicle_query: str = None         # --vehicle: the car that was asked for
    vehicle_found_by: str = None      # how it was found (visible / site search / URL search)

    @property
    def furthest_stage(self):
        passed = [s["stage"] for s in self.stages if s["ok"]]
        return max((STAGES.index(s) for s in passed if s in STAGES), default=-1)


def slugify(url):
    return re.sub(r"[^a-z0-9]+", "-", (urlparse(url).netloc + urlparse(url).path).lower()).strip("-")[:60]


# Mocked reply for --intercept. Dealer scripts check different keys before
# showing "thank you", so the common success keys are all set.
MOCK_LEAD_RESPONSE = {"success": True, "Success": True, "IsSuccess": True, "isSuccess": True,
                      "status": "success", "Status": "Success", "result": "success",
                      "leadId": "LC-INTERCEPTED", "LeadId": "LC-INTERCEPTED", "errors": []}


def install_intercept(page, captured):
    """--intercept: answer the lead request with a mocked 200 so it never
    reaches the dealer CRM; record the payload that WOULD have been sent."""
    def handler(route, request):
        try:
            body = request.post_data or ""
        except Exception:
            body = ""
        if request.method in ("POST", "PUT", "PATCH") and is_lead_body(body):
            captured.append({"method": request.method, "url": request.url[:200], "body": body})
            route.fulfill(status=200, content_type="application/json", body=json.dumps(MOCK_LEAD_RESPONSE))
        else:
            route.continue_()
    page.route("**/*", handler)


def payload_values(body: str):
    """Every value in a captured request body: JSON (nested), form-urlencoded,
    or multipart. Used to check the lead payload field by field."""
    from urllib.parse import parse_qsl
    vals = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif o is not None:
            vals.append(str(o).strip())
    try:
        walk(json.loads(body))
        return vals
    except (ValueError, TypeError):
        pass
    if "=" in body and "\n" not in body:
        return [v.strip() for _, v in parse_qsl(body, keep_blank_values=True)]
    # multipart/form-data: value lines between boundaries
    return [l.strip() for l in body.splitlines() if l.strip() and not l.startswith(("--", "Content-"))]


def payload_check(body, expected_zip=None, zip_filled=False):
    """Field-by-field check of the lead payload that WOULD have been sent.
    Returns {check: bool, ..., "ok": all required checks passed}."""
    vals = payload_values(body)
    digits = [re.sub(r"\D", "", v) for v in vals]
    b = body.lower()
    check = {
        "name": ("Test" in vals and "Lead" in vals) or "Test Lead" in vals,
        "email": "test@gmail.com" in vals,
        "phone": any(d[-10:] == "8476543210" for d in digits if d),
        "phone_as_sent": next((v for v, d in zip(vals, digits) if d[-10:] == "8476543210"), None),
        "zip": (expected_zip in vals) if zip_filled else None,  # None = form had no ZIP field
        "vehicle_context": bool(re.search(r"vin|stock|vehicle|dealer_?id|dealerid", b)),
    }
    # Fallback for bodies the parser can't split (nested encoded strings, odd
    # multipart): look for the values in the decoded text.
    from urllib.parse import unquote_plus
    text = unquote_plus(body.replace("\\u0040", "@"))
    if not check["email"]:
        check["email"] = "test@gmail.com" in text.lower()
    if not check["name"]:
        check["name"] = bool(re.search(r"\bTest\b", text) and re.search(r"\bLead\b", text))
    if not check["phone"]:
        check["phone"] = "8476543210" in re.sub(r"\D", "", text)
    required = ["name", "email", "phone"] + (["zip"] if zip_filled else [])
    check["ok"] = all(check[k] for k in required)
    return check


def run_site(url, out_dir: Path, headed=False, dry_run=False, max_vehicles=3,
             engine="auto", confirm_timeout=15, echo=print, intercept=False,
             proxy=None, qa_note=True, message=None, session=None, block_assets=True,
             start_vdp=None, vehicle_query=None, har_path=None, har_mode=None):
    if not url.startswith("http"):
        url = "https://" + url
    t0 = time.time()
    res = SiteResult(input_url=url)
    site_dir = out_dir / slugify(url)
    site_dir.mkdir(parents=True, exist_ok=True)
    res.artifacts = str(site_dir)

    def log(stage, ok, detail=""):
        res.stages.append({"stage": stage, "ok": ok, "detail": detail, "t": round(time.time() - t0, 1)})
        echo(f"  [{'ok' if ok else '--'}] {stage:<9} {detail}")

    def shot(name):
        path = site_dir / f"{len(res.stages):02d}-{name}.png"
        try:
            page.screenshot(path=str(path), full_page=False)
        except Exception:
            pass
        return str(path)

    own_session = session is None  # batches pass one shared browser in
    if own_session:
        session = BrowserSession(headed=headed, engine=engine, proxy=proxy)
    page = ctx = None
    try:
        if own_session:
            session.start()
        res.engine = session.engine_used
        if har_mode == "record" and not intercept:
            raise ValueError("HAR recording only runs with intercept=True (no real lead is ever sent)")
        ctx = session.new_context(block_assets=block_assets, har_path=har_path, har_mode=har_mode)
        res.har = f"{har_mode}:{har_path}" if har_mode else None
        ctx.tracing.start(screenshots=True, snapshots=True)
        page = ctx.new_page()

        # 1. Homepage -------------------------------------------------------
        nav.goto(page, url)
        html = page.content()
        res.platform = detect_platform(html)
        res.dealer_zip, res.zip_source = extract_zip(html)
        zip_gate = nav.handle_location_modal(page, res.dealer_zip)
        dismissed = nav.dismiss_overlays(page)
        log("homepage", True, f"platform={res.platform} zip={res.dealer_zip}({res.zip_source}) overlays_closed={dismissed} zip_gate={zip_gate}")
        shot("homepage")

        # 2. New-inventory page (SRP) ----------------------------------------
        if start_vdp:  # development shortcut: skip discovery, test one known vehicle
            vehicles = [start_vdp]
            res.inventory_url = "(skipped: --start-vdp)"
            log("inventory", True, f"skipped, --start-vdp {start_vdp}")
            candidates = []
        else:
            candidates = nav.rank_inventory_links(nav.all_links(page), page.url)
            root = f"{urlparse(page.url).scheme}://{urlparse(page.url).netloc}"
            fallbacks = [root + p for p in C.PLATFORM_NEW_PATHS.get(res.platform, []) + C.PLATFORM_NEW_PATHS["unknown"]]
            vehicles = []
            home = page.url
            for cand in candidates + [f for f in fallbacks if f not in candidates]:
                try:
                    resp = nav.goto(page, cand, referer=home)
                except nav.BlockedError as blocked:
                    log("blocked", False, f"{blocked}; retrying by clicking the link from the homepage")
                    resp = nav.click_through(page, home, cand)  # raises BlockedError if still blocked
                    if resp is None:
                        raise blocked
                except Exception:
                    continue
                if resp is not None and resp.status >= 400:  # 404 platform default: skip quickly
                    continue
                nav.handle_location_modal(page, res.dealer_zip)
                nav.dismiss_overlays(page)
                vehicles, waited = nav.wait_for_vehicle_links(page, lambda: jsonld_vehicle_urls(page.content()))
                if vehicles:
                    res.inventory_url = page.url
                    break
            if not res.inventory_url:
                log("inventory", False, f"tried {len(candidates)} scored links + platform defaults")
                if candidates:
                    res.outcome, res.detail = C.NO_VEHICLE, f"inventory link(s) found but no vehicle links: {candidates[:2]}"
                else:
                    res.outcome, res.detail = C.NO_INVENTORY, "no new-inventory link and no platform default path worked"
                return res
            log("inventory", True, f"{res.inventory_url} ({'scored link' if res.inventory_url.split('#')[0] in candidates else 'platform default'})")
            shot("inventory")
            log("vehicle", True, f"{len(vehicles)} vehicle links after {waited}s wait for cards")
            if vehicle_query:  # a specific car was requested: find it, never substitute another
                targets, how = nav.find_target_vehicle(page, vehicle_query, log)
                res.vehicle_query, res.vehicle_found_by = vehicle_query, how
                if not targets:
                    log("vehicle", False, f"'{vehicle_query}': {how}")
                    shot("vehicle-not-found")
                    res.outcome, res.detail = C.VEHICLE_NOT_FOUND, f"'{vehicle_query}' {how}"
                    return res
                log("vehicle", True, f"'{vehicle_query}' -> {len(targets)} match(es) via {how}")
                shot("vehicle-found")
                vehicles = targets

        # 3-6. Try up to N vehicles until a form is found -----------------
        srp = page.url  # inventory page: the natural "previous page" for every VDP
        for vdp in vehicles[:max_vehicles]:
            res.vehicles_tried += 1
            try:
                nav.goto(page, vdp, referer=srp)
            except nav.BlockedError as blocked:
                # covertchryslerdodgejeepram.com, 2026-12-17: VDP 403 on a direct jump
                log("blocked", False, f"{blocked}; retrying by clicking the vehicle on the inventory page")
                if nav.click_through(page, srp, vdp) is None:
                    raise blocked
            nav.dismiss_overlays(page)
            res.vdp_url = page.url
            if not res.dealer_zip:
                res.dealer_zip, res.zip_source = extract_zip(page.content())
            log("vdp", True, page.url)
            shot("vdp")

            found = open_lead_form(page, log)
            if not found:
                continue  # sold / in-transit / no form: try the next vehicle
            frame, form_id, info = found
            stable, waited = wait_for_stable_form(page, frame, form_id)
            if not stable:  # skeleton was swapped for a new form node: find it again
                found = find_lead_form(page) or found
                frame, form_id, info = found
                stable, more = wait_for_stable_form(page, frame, form_id)
                waited += more
            log("form", stable, f"hydration wait {waited}ms, {info['fields']} fields")
            report = fill_form(frame, form_id, res.dealer_zip, qa_note=qa_note, message=message)
            res.filled = report
            ok = all(k in report["filled"] for k in ("email",)) and (
                "phone" in report["filled"] or "first" in report["filled"] or "full" in report["filled"])
            log("fill", ok, f"filled={list(report['filled'])} honeypots_skipped={report['skipped_honeypots']} "
                            f"unfilled_required={report['unfilled_required']}")
            shot("filled")
            if dry_run:
                res.outcome, res.detail = C.DRY_RUN, "form filled, not submitted (--dry-run)"
                return res

            captured = []
            if intercept:
                install_intercept(page, captured)

            # Exactly one submit per site. Multi-step forms get one follow-up
            # click only if new empty fields appeared after the first one.
            outcome, detail, evidence = submit_and_verify(page, frame, form_id, confirm_timeout)
            if outcome == C.NO_CONFIRMATION:
                extra = fill_form(frame, form_id, res.dealer_zip, only_empty=True)
                if extra["filled"]:
                    log("submit", True, f"multi-step form, filled {list(extra['filled'])}")
                    outcome, detail, evidence = submit_and_verify(page, frame, form_id, confirm_timeout)
            if intercept:
                zip_filled = "zip" in report["filled"]
                evidence["intercepted"] = [dict(c, check=payload_check(c["body"], res.dealer_zip, zip_filled))
                                           for c in captured]
                if captured:
                    # A form can send several requests carrying the email (the
                    # lead plus tracking calls). Judge the most complete one.
                    keys = ("name", "email", "phone", "zip")
                    best = max(evidence["intercepted"],
                               key=lambda c: (c["check"]["ok"], sum(bool(c["check"][k]) for k in keys)))
                    best["judged"] = True
                    chk = best["check"]
                    res.payload_ok = chk["ok"]
                    bad = [k for k in ("name", "email", "phone", "zip") if chk[k] is False]
                    detail = (f"would be {outcome}; payload OK (phone sent as {chk['phone_as_sent']!r}"
                              f"{', zip ' + str(res.dealer_zip) if zip_filled else ''}"
                              f"{', vehicle context' if chk['vehicle_context'] else ''})"
                              if chk["ok"] else f"would be {outcome}; payload PROBLEMS: {bad}")
                else:
                    res.payload_ok = False
                    detail = f"no lead request captured (would be {outcome}: {detail})"
                outcome = C.INTERCEPTED
            log("submit", outcome not in (C.SUBMIT_FAILED,), evidence.get("submit_label", ""))
            log("confirm", outcome == C.CONFIRMED, f"{outcome}: {detail}")
            res.screenshot_path = shot("after-submit")
            res.outcome, res.detail, res.evidence = outcome, detail, evidence
            return res

        res.outcome, res.detail = C.FORM_NOT_FOUND, f"no lead form on {res.vehicles_tried} vehicle page(s)"
        return res

    except nav.BlockedError as e:
        log("blocked", False, str(e))
        res.outcome, res.detail = C.BLOCKED_WAF, str(e)
        return res
    except Exception as e:
        log("error", False, f"{type(e).__name__}: {str(e).splitlines()[0][:160]}")
        res.outcome, res.detail = C.ERROR, f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
        return res
    finally:
        if page:
            final = shot("final")
            res.screenshot_path = res.screenshot_path or final
        try:
            ctx.tracing.stop(path=str(site_dir / "trace.zip"))
        except Exception:
            pass
        try:
            ctx and ctx.close()
        except Exception:
            pass
        if own_session:
            session.close()
        res.seconds = round(time.time() - t0, 1)
        res.status = C.STATUS.get(res.outcome, "FAILED")
        lead = (res.evidence or {}).get("lead_request") or {}
        res.http_status = lead.get("status")
        res.endpoint_url = lead.get("url")
        res.confirmation_id = (res.evidence or {}).get("confirmation_id")
        res.ui_confirmation_text = (res.evidence or {}).get("success_text")
        res.confidence = (res.evidence or {}).get("confidence")
        (site_dir / "result.json").write_text(json.dumps(asdict(res), indent=2))