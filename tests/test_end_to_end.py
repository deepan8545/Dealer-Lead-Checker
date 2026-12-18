"""End-to-end runs against the local mock dealer sites.

Each case pins the outcome the tool MUST report, including the honest
failure codes (a blocked or unconfirmed run must never be reported as
CONFIRMED).
"""
import json
import os
import re

import pytest

from leadcheck import config as C
from leadcheck.runner import run_site
from tests import mock_sites

CASES = [
    # site, expected outcome, what it proves
    ("basic", C.CONFIRMED, "happy path, ZIP from JSON-LD, polluted 'New Specials' link skipped"),
    ("modal_iframe", C.CONFIRMED, "cookie wall, mega-menu, lazy SRP, CTA modal, iframe form, Full Name field"),
    ("shadow_react", C.CONFIRMED, "shadow DOM, disabled-until-input submit, honeypot, ZIP from footer"),
    ("captcha", C.BLOCKED_CAPTCHA, "CAPTCHA after submit is reported as blocked"),
    ("false_positive", C.FAILED_SERVER, "existing 'thank you' text + 500 from lead API is NOT a confirmation"),
    ("sold_first", C.CONFIRMED, "first vehicle sold (no form): falls back to the next vehicle"),
    ("waf", C.BLOCKED_WAF, "403 bot wall is reported as blocked"),
    ("required_extras", C.CONFIRMED, "required select + consent checkbox + 10-digit phone, thank-you redirect"),
    ("no_inventory", C.NO_INVENTORY, "site without new inventory is reported, not guessed"),
    ("silent", C.SUBMITTED_UNCONFIRMED, "accepted POST without a receipt message is not counted as confirmed"),
    # round 2: 2026 failure-point checklist
    ("cross_origin", C.CONFIRMED, "form in a cross-origin (out-of-process) iframe mounted by a CTA"),
    ("formless_graphql", C.CONFIRMED, "no <form>, hashed classes, aria-label only, GraphQL mutation with leadId"),
    ("fake_success", C.FALSE_POSITIVE, "'Thank you' shown but the lead API returned 500"),
    ("fake_success_gql", C.FALSE_POSITIVE, "'Thanks' shown but GraphQL 200 carried errors (dedupe)"),
    ("hydration", C.CONFIRMED, "disabled skeleton form replaced by the live form 1.5 s later"),
    ("zip_modal", C.CONFIRMED, "location gate needs the dealer ZIP before inventory links appear"),
    # round 3: behaviour seen on the two real sites + latency work
    ("chatty", C.CONFIRMED, "never network-idle, skeleton SRP, DealerOn VDP URL, 'Confirm Availability' + 'Get Quote'"),
    ("botcheck", C.CONFIRMED, "page blocks webdriver / HeadlessChrome / UA-platform mismatch; stealth must pass"),
    ("late_vdp", C.CONFIRMED, "VDP form appears 2.5 s late with no CTA; tool must keep looking"),
    # round 4: seen in the first live intercept run (2026-12-17)
    ("inline_nosubmit", C.CONFIRMED, "inline form has no usable submit; the 'Check Availability' form is used instead"),
    ("waf_deeplink", C.CONFIRMED, "deep inventory URL is 403 without a same-site Referer; tool navigates like a visitor"),
]


# Test-harness only: lets a 127.0.0.1 page frame another local port
# (cross_origin mock). Chrome blocks that by default; public sites are unaffected.
os.environ.setdefault("LEADCHECK_BROWSER_ARGS", "--disable-features=LocalNetworkAccessChecks")


@pytest.fixture(scope="module")
def server():
    s = mock_sites.start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


@pytest.mark.parametrize("site,expected,why", CASES, ids=[c[0] for c in CASES])
def test_site(server, tmp_path, site, expected, why):
    mock_sites.Handler.leads.clear()
    res = run_site(f"{server}/{site}/", tmp_path, confirm_timeout=5, echo=lambda *_: None)
    assert res.outcome == expected, f"{why}\n{res.detail}\n" + "\n".join(map(str, res.stages))

    leads = [l["data"] for l in mock_sites.Handler.leads if l["site"] == site]
    assert len(leads) <= 1, "never more than one submission per site"
    if expected in (C.CONFIRMED, C.FALSE_POSITIVE):
        lead = leads[0]
        raw = json.dumps(lead)
        assert "test@gmail.com" in raw
        assert '"Test"' in raw or '"Test Lead"' in raw
        assert "8476543210" in re.sub(r"\D", "", raw)
        assert res.endpoint_url and res.http_status is not None, "lead request must be identified"
    if expected == C.CONFIRMED:
        assert res.status == "SUCCESS" and res.ui_confirmation_text
        assert res.confidence == "high", "UI receipt + accepted lead request"
        assert res.screenshot_path and "after-submit" in res.screenshot_path
    if expected == C.FALSE_POSITIVE:
        assert res.status == "FALSE_POSITIVE"
    if site == "formless_graphql":
        assert res.confirmation_id == "GQL-7781" and res.endpoint_url.endswith("/graphql")
        assert lead["variables"]["in"]["vin"] == mock_sites.VIN1, "hidden VIN context field preserved"
    if site == "basic":
        assert res.confirmation_id == "L-1001"
        assert lead["comments"] == C.QA_NOTE
    if site == "basic":
        assert lead["zip"] == "60126" and res.zip_source == "json-ld"
    if site == "shadow_react":
        assert lead["hp_website"] == "", "honeypot must stay empty"
        assert lead["postal_code"] == "75201"
    if site == "modal_iframe":
        assert lead["fullName"] == "Test Lead"
    if site == "sold_first":
        assert res.vehicles_tried == 2
    if site == "required_extras":
        assert lead["contactPref"] == "email" and lead["agree"] == "on" and lead["phone"] == "8476543210"


@pytest.mark.parametrize("site", ["basic", "cross_origin"])
def test_intercept_mode_never_reaches_the_crm(server, tmp_path, site):
    """--intercept answers the lead request with a mocked 200 inside the browser."""
    mock_sites.Handler.leads.clear()
    res = run_site(f"{server}/{site}/", tmp_path, confirm_timeout=5, intercept=True, echo=lambda *_: None)
    assert res.outcome == C.INTERCEPTED and res.status == "TEST_MODE", res.detail
    assert [l for l in mock_sites.Handler.leads if l["site"] == site] == [], "nothing may reach the server"
    check = res.evidence["intercepted"][-1]["check"]
    assert check["email"] and check["phone"] and check["name"], check
    assert "would be CONFIRMED" in res.detail


VEHICLE_CASES = [
    # site, requested car, expected outcome, expected VDP fragment, how it should be found
    ("target_search", "2026 Honda Ridgeline RTL Truck Crew Cab", C.CONFIRMED,
     "2026-Honda-Ridgeline-b2bdd277", "site search box"),
    ("target_visible", "2026 Ford Bronco Sport", C.CONFIRMED,
     "Bronco+Sport", "visible on inventory page"),
    ("target_missing", "2026 Honda Odyssey", C.VEHICLE_NOT_FOUND, None, "not found"),
]


@pytest.mark.parametrize("site,car,expected,vdp_part,how", VEHICLE_CASES, ids=[c[0] for c in VEHICLE_CASES])
def test_find_specific_vehicle(server, tmp_path, site, car, expected, vdp_part, how):
    mock_sites.Handler.leads.clear()
    res = run_site(f"{server}/{site}/", tmp_path, confirm_timeout=5, vehicle_query=car, echo=lambda *_: None)
    assert res.outcome == expected, f"{res.detail}\n" + "\n".join(map(str, res.stages))
    assert how in (res.vehicle_found_by or "")
    if vdp_part:
        assert vdp_part in res.vdp_url
        # the lead must come from the requested car's page, never a substitute
        assert [l["site"] for l in mock_sites.Handler.leads] == [site]
    else:
        assert mock_sites.Handler.leads == [], "no submission when the car isn't found"


def test_chatty_site_is_fast(server, tmp_path):
    """Latency guard: a never-idle page took 36 s before the smart-wait work."""
    res = run_site(f"{server}/chatty/", tmp_path, confirm_timeout=5, echo=lambda *_: None)
    assert res.outcome == C.CONFIRMED and res.seconds < 25, res.seconds


def test_plain_playwright_engine_also_passes_bot_checks(server, tmp_path):
    """Fallback engine (no Patchright) must still hide navigator.webdriver etc.
    Runs in its own process: Patchright and Playwright share a process badly
    (the CLI only ever uses one engine per process)."""
    import subprocess
    import sys
    code = (
        "import json, sys; from pathlib import Path; from leadcheck.runner import run_site; "
        f"r = run_site('{server}/botcheck/', Path(r'{tmp_path}'), engine='playwright', confirm_timeout=5, echo=lambda *a: None); "
        "print(json.dumps({'outcome': r.outcome, 'engine': r.engine, 'detail': r.detail}))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert res["outcome"] == C.CONFIRMED, res
    assert res["engine"].startswith("playwright")


def test_start_vdp_shortcut(server, tmp_path):
    vdp = f"{server}/chatty/new-Virginia+Beach-2026-Ford-F+150-XLT-{mock_sites.VIN1}"
    res = run_site(f"{server}/chatty/", tmp_path, confirm_timeout=5, start_vdp=vdp, echo=lambda *_: None)
    assert res.outcome == C.CONFIRMED and res.inventory_url.startswith("(skipped")


def test_dry_run_never_submits(server, tmp_path):
    mock_sites.Handler.leads.clear()
    res = run_site(f"{server}/basic/", tmp_path, dry_run=True, echo=lambda *_: None)
    assert res.outcome == C.DRY_RUN
    assert mock_sites.Handler.leads == []