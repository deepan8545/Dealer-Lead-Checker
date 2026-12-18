"""Regression tests built from REAL dealership sites (observed 2026-12-16).

The link lists are the actual menu items on each homepage. If a rule change
makes the tool pick the wrong inventory page on a real site, these fail.

Observed but not testable offline (the browser handles it live):
both sites render inventory cards with JavaScript. The raw HTML of the
inventory page has only placeholders and no vehicle links.
"""
import re

from leadcheck import config as C
from leadcheck.navigation import rank_inventory_links
from leadcheck.site_info import detect_platform, extract_zip


def links(base, pairs):
    return [{"href": base.rstrip("/") + path, "text": text} for path, text in pairs]


# Lute Riley Honda, Richardson TX. Platform: Dealer.com
LUTE_RILEY = "https://www.luterileyhonda.com/"
LUTE_RILEY_MENU = [
    ("/new-inventory/index.htm", "New Vehicles"),
    ("/promotions/new/index.htm", "New Specials"),
    ("/used-cars/richardson.htm", "All Pre-Owned Vehicles"),
    ("/featured-vehicles/pre-owned.htm", "Pre-Owned Specials"),
    ("/bargain-inventory/index.htm", "Vehicles Under $22K"),
    ("/promotions/used/index.htm", "Used Inventory Specials"),
    ("/promotions/new/index.htm", "New Vehicle Specials"),
    ("/global-incentives/index.htm", "National Honda Offers"),
    ("/new-honda/accord.htm", "Accord"),  # model research page, not inventory
]

# Beach Ford, Virginia Beach VA. Platform: DealerOn
BEACH_FORD = "https://www.beachford.com/"
BEACH_FORD_MENU = [
    ("/searchnew.html", "Search Inventory"),           # under the "New" menu
    ("/testdrive.aspx", "Schedule Test Drive"),
    ("/new-ford-lease-deals-finance-prices-virginia-beach-va-dtw", "New Ford offers"),
    ("/new-fords-under-35k.html", "New Fords Under $35K"),
    ("/specialty-vehicles", "Specialty Vehicles"),
    ("/custom-build-price.html", "Custom Order"),
    ("/searchused.aspx", "Search Inventory"),          # SAME text, under "Used"
    ("/certified-pre-owned-inventory.html", "Certified Pre-Owned Inventory"),
    ("/deals.html", "Deals"),
]


def test_dealer_com_site_picks_new_inventory_not_specials():
    ranked = rank_inventory_links(links(LUTE_RILEY, LUTE_RILEY_MENU), LUTE_RILEY)
    assert ranked == ["https://www.luterileyhonda.com/new-inventory/index.htm"]


def test_dealeron_site_tells_new_from_used_when_link_text_is_identical():
    ranked = rank_inventory_links(links(BEACH_FORD, BEACH_FORD_MENU), BEACH_FORD)
    assert ranked[0] == "https://www.beachford.com/searchnew.html"
    assert "https://www.beachford.com/searchused.aspx" not in ranked


def test_real_footer_addresses_give_dealer_zip():
    assert extract_zip("<footer>1331 N Central Expy Richardson, TX 75080</footer>") == ("75080", "address-text")
    assert extract_zip("<p>2717 Virginia Beach Blvd., Virginia Beach, VA 23452</p>") == ("23452", "address-text")


def test_real_platform_fingerprints():
    # Lute Riley: images on pictures.dealer.com, meta providerID "DDC"
    assert detect_platform('<img src="https://pictures.dealer.com/l/x.jpg">') == "dealer.com"
    # Beach Ford: footer "Copyright (c) 2026 by DealerOn"
    assert detect_platform("<footer>Copyright &copy; 2026 by DealerOn</footer>") == "dealeron"


def test_dealeron_get_quote_button_opens_the_price_form():
    assert any(re.search(p, "Get Quote", re.I) for p in C.CTA_PATTERNS)


def test_beach_ford_confirm_availability_button_is_found_in_browser():
    """Regression, 2026-12-16: the real button repeats its text in innerText,
    aria-label and title (~62 chars joined). CTA_JS used to drop it as too long."""
    from playwright.sync_api import sync_playwright
    from leadcheck.forms import CTA_JS
    html = (
        '<button id="confirm-availability" class="lead-action btn" '
        'aria-label="Confirm Availability" title="Confirm Availability">'
        '<i class="fa fa-check"></i><span class="lead-action__label">\nConfirm Availability\n</span>'
        '</button>'
    )
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(html)
        ctas = page.evaluate(CTA_JS, [C.CTA_PATTERNS[0], C.CTA_EXCLUDE.pattern])
        browser.close()
    assert [c["label"] for c in ctas] == ["Confirm Availability"]


def test_buttons_seen_by_hand_on_real_vdps():
    """Clicked manually on 2026-12-16: Lute Riley VDP 'Get More Information',
    Beach Ford VDP 'Confirm Availability'. Both must be recognised as CTAs."""
    for label in ("Get More Information", "Confirm Availability"):
        assert any(re.search(p, label, re.I) for p in C.CTA_PATTERNS), label
        assert not C.CTA_EXCLUDE.search(label), label


# Real vehicle pages found 2026-12-16 (used as test examples)
LUTE_RILEY_CRV = "https://www.luterileyhonda.com/new/Honda/2026-Honda-CR-V-a1233863ac18162841248f683dc69c70.htm"  # VIN 2HKRS3H70TH333620
BEACH_FORD_F150 = "https://www.beachford.com/new-Virginia+Beach-2026-Ford-F+150-XLT-1FTFW3L8XTFB12916"


def test_real_vdp_urls_are_recognised():
    from leadcheck.navigation import is_vdp_url
    assert is_vdp_url(LUTE_RILEY_CRV)    # Dealer.com: /new/<Make>/<year>-... + hash, no VIN in URL
    assert is_vdp_url(BEACH_FORD_F150)   # DealerOn: VIN at the end of the URL
    # Dealer.com lists the same car under several paths; all are VDPs
    assert is_vdp_url("https://www.luterileyhonda.com/new-inventory/Honda/2026-Honda-CR-V-ea6454c2ac184438c39004d69aec4465.htm")
    # model research and SRP pages are not
    assert not is_vdp_url("https://www.luterileyhonda.com/new-honda/accord.htm")
    assert not is_vdp_url("https://www.luterileyhonda.com/new-inventory/index.htm?model=CR-V")
    assert not is_vdp_url("https://www.beachford.com/new/Ford/$item.windowStickerUrl")  # unfilled template link seen on the site


def test_specialist_receipt_wording():
    assert C.SUCCESS_TEXT.search("thank you! a specialist will contact you shortly.")
    assert C.SUCCESS_TEXT.search("one of our product specialists will reach out soon")


def test_commercial_links_are_penalised():
    from leadcheck.navigation import score_inventory_link
    assert score_inventory_link("https://x.com/commercial-new/index.htm", "Commercial Vehicles", "https://x.com/") < 0


# Cars requested for testing (2026-12-16)
RIDGELINE = "https://www.luterileyhonda.com/new/Honda/2026-Honda-Ridgeline-b2bdd277ac1828bf091d87012e193319.htm"
BRONCO_SPORT = "https://www.beachford.com/new-Virginia+Beach-2026-Ford-Bronco+Sport-Big+Bend-3FMCR9BN8TRE54982"


def test_requested_cars_match_their_real_urls():
    from leadcheck.navigation import is_vdp_url, match_vehicles, score_vehicle_match
    assert is_vdp_url(RIDGELINE) and is_vdp_url(BRONCO_SPORT)
    assert score_vehicle_match(RIDGELINE, "2026 Honda Ridgeline RTL", "2026 Honda Ridgeline RTL Truck Crew Cab") > 0
    # DealerOn encodes spaces as "+": "Bronco+Sport" must read as two words
    assert score_vehicle_match(BRONCO_SPORT, "", "2026 Ford Bronco Sport") == 4
    plain_bronco = "https://www.beachford.com/new-Virginia+Beach-2026-Ford-Bronco-Big+Bend-1FMDE1BH0TLA12345"
    links = [{"href": plain_bronco, "text": "2026 Ford Bronco Big Bend"},
             {"href": BRONCO_SPORT, "text": "2026 Ford Bronco Sport Big Bend"}]
    assert match_vehicles(links, "2026 Ford Bronco Sport", "https://www.beachford.com/") == [BRONCO_SPORT]
    # wrong model or year never matches
    assert score_vehicle_match(RIDGELINE, "2026 Honda Ridgeline RTL", "2026 Honda Pilot") == -1
    assert score_vehicle_match(RIDGELINE, "2026 Honda Ridgeline RTL", "2025 Honda Ridgeline") == -1