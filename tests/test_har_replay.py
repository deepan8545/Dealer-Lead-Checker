"""Record-and-replay: real site traffic captured with `leadcheck record` and
replayed offline. Replays run on every `pytest` (deterministic, no network).

Add a site:  python -m leadcheck record https://www.dealer.com --vehicle "2026 ..." --har tests/har/dealer.har
That writes dealer.har + dealer.json (manifest) and is picked up here.
"""
import json
import os
from pathlib import Path

import pytest

from leadcheck import config as C
from leadcheck.runner import run_site
from tests import mock_sites

os.environ.setdefault("LEADCHECK_BROWSER_ARGS", "--disable-features=LocalNetworkAccessChecks")
HAR_DIR = Path(__file__).parent / "har"
MANIFESTS = sorted(HAR_DIR.glob("*.json"))


@pytest.mark.har
@pytest.mark.parametrize("manifest", MANIFESTS, ids=[m.stem for m in MANIFESTS])
def test_replay_recorded_site(manifest, tmp_path):
    """Replays a recorded real site: same flow must still reach a valid payload."""
    m = json.loads(manifest.read_text())
    res = run_site(m["homepage"], tmp_path, intercept=True, vehicle_query=m.get("vehicle"),
                   har_path=str(HAR_DIR / m["har"]), har_mode="replay", confirm_timeout=8, echo=lambda *_: None)
    assert res.outcome == C.INTERCEPTED, f"{res.detail}\n" + "\n".join(map(str, res.stages))
    assert res.payload_ok, res.detail
    if m.get("vdp_url"):
        assert res.vdp_url == m["vdp_url"], "replay picked a different vehicle than the recording"


@pytest.mark.har
def test_har_record_then_replay_with_server_down(tmp_path):
    """Self-test of the mechanism: record a mock site, SHUT THE SERVER DOWN,
    replay from the HAR alone. Proves replays never need the live site."""
    server = mock_sites.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    har = tmp_path / "site.har"
    car = "2026 Ford Bronco Sport"
    rec = run_site(f"{base}/target_visible/", tmp_path / "rec", intercept=True, vehicle_query=car,
                   har_path=str(har), har_mode="record", confirm_timeout=5, echo=lambda *_: None)
    assert rec.outcome == C.INTERCEPTED and rec.payload_ok and har.stat().st_size > 1000
    server.shutdown()
    server.server_close()
    mock_sites.Handler.leads.clear()

    rep = run_site(f"{base}/target_visible/", tmp_path / "rep", intercept=True, vehicle_query=car,
                   har_path=str(har), har_mode="replay", confirm_timeout=5, echo=lambda *_: None)
    assert rep.outcome == C.INTERCEPTED and rep.payload_ok, rep.detail
    assert rep.vdp_url == rec.vdp_url
    assert mock_sites.Handler.leads == []


def test_recording_refuses_to_send_a_real_lead(tmp_path):
    res = run_site("http://127.0.0.1:9/", tmp_path, har_path=str(tmp_path / "x.har"), har_mode="record",
                   echo=lambda *_: None)
    assert res.outcome == C.ERROR and "intercept" in res.detail
