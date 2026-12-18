"""Unit tests for the pure decision rules (no browser needed)."""
from leadcheck import config as C
from leadcheck.forms import classify_field
from leadcheck.navigation import is_vdp_url, rank_inventory_links, score_inventory_link
from leadcheck.site_info import detect_platform, extract_zip

BASE = "https://www.mockmotors.com/"


def links(*pairs):
    return [{"href": h, "text": t} for h, t in pairs]


# ---------------------------------------------------------------- navigation
def test_new_inventory_beats_used_specials_and_research():
    ranked = rank_inventory_links(links(
        ("https://www.mockmotors.com/used-inventory/", "Used Inventory"),
        ("https://www.mockmotors.com/new-specials/", "New Vehicle Specials"),
        ("https://www.mockmotors.com/showroom/", "New Model Research"),
        ("https://www.mockmotors.com/certified/", "Certified Pre-Owned"),
        ("https://www.mockmotors.com/new-inventory/index.htm", "New Inventory"),
    ), BASE)
    assert ranked[0].endswith("/new-inventory/index.htm")
    assert len(ranked) == 1


def test_platform_url_shapes_score_as_new_inventory():
    for href in ("https://www.mockmotors.com/new-vehicles/", "https://www.mockmotors.com/searchnew.aspx",
                 "https://www.mockmotors.com/inventory/new/", "https://www.mockmotors.com/search/new/"):
        assert score_inventory_link(href, "", BASE) >= 40, href


def test_external_and_javascript_links_are_penalised():
    assert score_inventory_link("javascript:void(0)", "New Inventory", BASE) < 0
    assert score_inventory_link("https://othersite.com/new-inventory/", "New Inventory", BASE) < \
        score_inventory_link("https://www.mockmotors.com/new-inventory/", "New Inventory", BASE)


def test_vdp_detection():
    assert is_vdp_url("https://x.com/new/Honda/2026-Honda-Civic-2HGFE2F59TH000001.htm")
    assert is_vdp_url("https://x.com/vehicle-details/2026-toyota-camry")
    assert is_vdp_url("https://x.com/inventory/new-2026-ford-f-150-123/")
    assert not is_vdp_url("https://x.com/new-inventory/index.htm?model=Civic")
    assert not is_vdp_url("https://x.com/used/2019-Honda-Civic-2HGFE2F59TH000001.htm")
    assert not is_vdp_url("https://x.com/order/12345678901234567")  # 17 digits, no letters: not a VIN


# ---------------------------------------------------------------- site info
def test_zip_from_jsonld_first():
    html = '<script type="application/ld+json">{"@type":"AutoDealer","address":{"postalCode":"60126"}}</script>' \
           '<footer>Dallas, TX 75201</footer>'
    assert extract_zip(html) == ("60126", "json-ld")


def test_zip_from_footer_address():
    assert extract_zip("<footer>500 Elm St, Dallas, TX 75201-1234</footer>") == ("75201", "address-text")


def test_zip_ignores_random_numbers():
    assert extract_zip("<p>Stock #12345, 60126 miles</p>") == (None, None)


def test_platform_fingerprints():
    assert detect_platform('<script src="https://static.dealer.com/v9/x.js">') == "dealer.com"
    assert detect_platform('<link href="https://cdn.dealerinspire.com/a.css">') == "dealerinspire"
    assert detect_platform('<script src="/dealeron/js/app.js">') == "dealeron"
    assert detect_platform("<html></html>") == "unknown"


# ---------------------------------------------------------------- form fields
def meta(**kw):
    base = {"tag": "input", "type": "text", "name": "", "id": "", "attrs": "", "label": "",
            "visible": True, "offscreen": False, "tabindex": None}
    base.update(kw)
    if not base["attrs"]:
        base["attrs"] = f"{base['name']} {base['id']}"
    return base


def test_field_classification():
    assert classify_field(meta(name="firstName")) == "first"
    assert classify_field(meta(name="contact_lname")) == "last"
    assert classify_field(meta(name="x1", label="Full Name")) == "full"
    assert classify_field(meta(type="email", name="e")) == "email"
    assert classify_field(meta(type="tel", name="p")) == "phone"
    assert classify_field(meta(name="postal_code")) == "zip"
    assert classify_field(meta(tag="textarea", name="comments")) == "comments"
    assert classify_field(meta(name="autocomplete", attrs="given-name")) == "first"
    # Regression: "fullName" contains "lname" and was once filled as a last name.
    assert classify_field(meta(name="fullName", attrs="fullName Full Name")) == "full"
    assert classify_field(meta(name="fname")) == "first"
    assert classify_field(meta(name="lname")) == "last"


def test_honeypots_and_hidden_fields_are_never_filled():
    assert classify_field(meta(name="hp_website", tabindex="-1", offscreen=True)) == "honeypot"
    assert classify_field(meta(name="first_name2", visible=False)) == "skip"
    assert classify_field(meta(type="hidden", name="vin")) == "skip"


def test_company_name_is_not_full_name():
    assert classify_field(meta(name="companyName", label="Company Name")) == "other"


# ---------------------------------------------------------------- verification text
def test_success_regex_ignores_marketing_thank_yous():
    assert C.SUCCESS_TEXT.search("thank you! we received your request.")
    assert C.SUCCESS_TEXT.search("your request has been submitted successfully.")
    assert not C.SUCCESS_TEXT.search("thank you for visiting our dealership.")
    assert not C.SUCCESS_TEXT.search("thank you for choosing mock kia!")


# ---------------------------------------------------------------- network layer
from leadcheck.verify import body_rejects, find_confirmation_id, is_lead_body  # noqa: E402


def test_lead_request_identified_by_our_email_in_any_encoding():
    assert is_lead_body('{"email":"test@gmail.com"}')
    assert is_lead_body("first=Test&email=test%40gmail.com")
    assert not is_lead_body('{"event":"page_view"}')


def test_confirmation_id_found_anywhere_in_response():
    assert find_confirmation_id({"data": {"createLead": {"leadId": "GQL-7781"}}}) == "GQL-7781"
    assert find_confirmation_id({"result": {"confirmationNumber": 99812}}) == "99812"
    assert find_confirmation_id({"ok": True}) is None


def test_200_with_errors_is_a_rejection():
    assert body_rejects({"errors": [{"message": "duplicate"}]})
    assert body_rejects({"success": False})
    assert body_rejects({"status": "error"})
    assert not body_rejects({"ok": True, "leadId": "1"})


def test_confirmation_number_in_receipt_text():
    assert C.CONFIRMATION_IN_TEXT.search("message sent! confirmation #gql-7781").group(1) == "gql-7781"



def test_consent_rules_tick_terms_but_not_marketing_opt_ins():
    from leadcheck.forms import CONSENT, MARKETING_OPT_IN
    terms = "I agree to the terms and privacy policy"
    sms = "I consent to receive marketing text messages"
    assert CONSENT.search(terms) and not MARKETING_OPT_IN.search(terms)
    assert MARKETING_OPT_IN.search(sms)  # left unticked unless the form marks it required


# ---------------------------------------------------------------- payload + canary checks
def test_payload_check_field_by_field():
    from leadcheck.runner import payload_check
    ok = payload_check('{"firstName":"Test","lastName":"Lead","email":"test@gmail.com",'
                       '"phone":"847-654-3210","zip":"75080","vin":"2HKRS3H70TH333620"}', "75080", True)
    assert ok["ok"] and ok["phone_as_sent"] == "847-654-3210" and ok["vehicle_context"]
    form = payload_check("name=Test+Lead&email=test%40gmail.com&phone=8476543210", None, False)
    assert form["ok"] and form["zip"] is None
    missing_zip = payload_check('{"firstName":"Test","lastName":"Lead","email":"test@gmail.com","phone":"8476543210"}',
                                "23452", True)
    assert not missing_zip["ok"] and missing_zip["zip"] is False


def test_canary_checks_flag_drift():
    from leadcheck.canary import canary_checks
    good = {"outcome": "DRY_RUN", "inventory_url": "x", "vdp_url": "y", "dealer_zip": "75080",
            "stages": [{"stage": "homepage", "ok": True}, {"stage": "form", "ok": True}],
            "filled": {"filled": {"first": "Test", "email": "e", "phone": "p"}}}
    assert canary_checks(good)["ok"]
    drift = dict(good, vdp_url=None, outcome="NO_VEHICLE")
    assert not canary_checks(drift)["ok"] and not canary_checks(drift)["vdp_found"]
