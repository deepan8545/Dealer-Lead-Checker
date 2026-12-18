"""LIVE dealer-site tests. Opt-in only (pytest.ini excludes them by default).

  pytest -m canary -v   read-only drift check: dry run, never clicks submit
  pytest -m live -v     full flow with --intercept: the lead request is caught in
                        the browser and answered with a mocked 200; nothing
                        reaches the dealer's CRM

Sites come from $LEADCHECK_LIVE_SITES, else sites.txt, else sites.example.txt
(one per line, optional "| car name").
"""
import os
import re
from pathlib import Path

import pytest

from leadcheck import config as C
from leadcheck.canary import canary_checks
from leadcheck.runner import run_site

ROOT = Path(__file__).parent.parent


def live_sites():
    path = os.environ.get("LEADCHECK_LIVE_SITES") or (
        ROOT / "sites.txt" if (ROOT / "sites.txt").exists() else ROOT / "sites.example.txt")
    out = []
    for line in Path(path).read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            url, _, car = line.partition("|")
            out.append((url.strip(), car.strip() or None))
    return out


SITES = live_sites()
IDS = [u.split("//")[-1].split("/")[0] for u, _ in SITES]


@pytest.mark.canary
@pytest.mark.parametrize("url,car", SITES, ids=IDS)
def test_canary_site_still_matches_expectations(url, car, tmp_path):
    res = run_site(url, tmp_path, dry_run=True, vehicle_query=car, echo=print)
    checks = canary_checks(res)
    failed = [k for k, v in checks.items() if k != "ok" and not v]
    assert checks["ok"], f"drift on {url}: {failed} | {res.outcome}: {res.detail} | artifacts: {res.artifacts}"


@pytest.mark.live
@pytest.mark.parametrize("url,car", SITES, ids=IDS)
def test_live_intercept_payload(url, car, tmp_path):
    res = run_site(url, tmp_path, intercept=True, vehicle_query=car, echo=print)
    assert res.outcome == C.INTERCEPTED, f"{res.outcome}: {res.detail} | artifacts: {res.artifacts}"
    assert res.payload_ok, res.detail
    # The dealer's own "thank you" depends on its real server reply, which
    # intercept replaces. So the UI part is reported, not required.
    assert re.search(r"would be (CONFIRMED|SUBMITTED_UNCONFIRMED)", res.detail), res.detail