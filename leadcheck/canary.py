"""Read-only canary checks: is each live site still shaped the way the tool expects?

Runs the full flow in dry-run mode (fills the form, never clicks submit) and
turns the result into pass/fail checks. Meant to run on a schedule so a
platform template change is caught before real runs start failing.
"""
from . import config as C

CHECKS = [
    ("passed_bot_wall", "homepage loaded (no WAF / bot wall)"),
    ("inventory_found", "new-inventory page resolved"),
    ("vdp_found", "a vehicle details page opened"),
    ("zip_found", "dealer ZIP extracted"),
    ("form_found", "lead form found (inline or behind a CTA)"),
    ("fields_fillable", "first/full name, email and phone filled"),
]


def canary_checks(res):
    """res: SiteResult or its dict. Returns {check: bool, ..., "ok": bool}."""
    r = res if isinstance(res, dict) else res.__dict__
    stages = r.get("stages") or []
    ok_stage = lambda name: any(s["stage"] == name and s["ok"] for s in stages)
    filled = (r.get("filled") or {}).get("filled", {})
    out = {
        "passed_bot_wall": ok_stage("homepage") and r.get("outcome") != C.BLOCKED_WAF,
        "inventory_found": bool(r.get("inventory_url")),
        "vdp_found": bool(r.get("vdp_url")),
        "zip_found": bool(r.get("dealer_zip")),
        "form_found": ok_stage("form"),
        "fields_fillable": "email" in filled and "phone" in filled and ("first" in filled or "full" in filled),
    }
    out["ok"] = all(out.values())
    return out
