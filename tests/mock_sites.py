"""Local mock dealership sites, one per edge case, plus a tiny HTTP server.

Each site reproduces a blocker seen on real dealer platforms, so the tool
can be tested offline, repeatably, and without sending leads to real
dealers. Run `python tests/mock_sites.py` to browse them at
http://127.0.0.1:8765/<site>/
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VIN1, VIN2 = "2HGFE2F59TH000001", "2HGFE2F59TH000002"

SEND_JS = """
<script>
async function sendLead(form, site) {
  const data = Object.fromEntries(new FormData(form).entries());
  return fetch('/' + site + '/api/lead', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                          body: JSON.stringify(data)});
}
</script>"""


def page(title, body, head=""):
    return f"<!doctype html><html><head><title>{title}</title>{head}{SEND_JS}</head><body>{body}</body></html>"


def jsonld(zip_code):
    return ('<script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "AutoDealer", "name": "Mock Motors",
        "address": {"@type": "PostalAddress", "streetAddress": "1 Main St", "postalCode": zip_code}}) + "</script>")


def inline_form(site, fields_html, on_ok_js, button="Send"):
    return f"""
<form id="lead" novalidate>
  {fields_html}
  <button type="submit">{button}</button>
</form>
<script>
document.getElementById('lead').addEventListener('submit', async e => {{
  e.preventDefault();
  const form = e.target;
  const r = await sendLead(form, '{site}');
  {on_ok_js}
}});
</script>"""


STD_FIELDS = """
  <label for="fn">First Name*</label><input id="fn" name="firstName" required>
  <label for="ln">Last Name*</label><input id="ln" name="lastName" required>
  <label for="em">Email*</label><input id="em" name="email" type="email" required>
  <label for="ph">Phone*</label><input id="ph" name="phone" type="tel" required>
  <label for="zp">Zip Code*</label><input id="zp" name="zip" required>
  <label for="cm">Comments</label><textarea id="cm" name="comments"></textarea>"""

REPLACE_WITH_THANKS = "if (r.ok) form.outerHTML = '<div class=\"msg\">Thank you! We received your request.</div>';"


def srp(site, vdp_paths, lazy=False):
    links = "".join(f'<div class="card"><a href="{p}">2026 Vehicle {i}</a></div>' for i, p in enumerate(vdp_paths, 1))
    if lazy:  # cards injected after load, like XHR/GraphQL-driven SRPs
        return page("New Inventory", f"""<h1>New Inventory</h1><div id="grid">Loading...</div>
<script>setTimeout(() => {{ document.getElementById('grid').innerHTML = {json.dumps(links)}; }}, 1500);</script>""")
    return page("New Inventory", f"<h1>New Inventory</h1>{links}")


SITES = {}

# 1. basic: clean happy path, ZIP only in JSON-LD -----------------------------
SITES["basic"] = {
    "/basic/": page("Mock Honda", f"""{jsonld('60126')}
<nav><a href="/basic/used-inventory/">Used Inventory</a> <a href="/basic/new-inventory/">New Inventory</a>
<a href="/basic/service/">Service</a> <a href="/basic/new-specials/">New Vehicle Specials</a></nav><h1>Welcome</h1>"""),
    "/basic/new-inventory/": srp("basic", [f"/basic/vehicle-details/new-2026-honda-civic-{VIN1}.htm",
                                           f"/basic/vehicle-details/new-2026-honda-civic-{VIN2}.htm"]),
    f"/basic/vehicle-details/new-2026-honda-civic-{VIN1}.htm": page("2026 Civic", "<h1>2026 Honda Civic</h1>"
        + inline_form("basic", STD_FIELDS, REPLACE_WITH_THANKS)),
}

# 2. modal_iframe: cookie wall, mega-menu, polluted links, lazy SRP,
#    CTA-gated modal, form inside an iframe, single Full Name field,
#    pre-existing "Thank you for visiting" text (false-positive trap) ------------
SITES["modal_iframe"] = {
    "/modal_iframe/": page("Mock Toyota", """
<div id="cookie-consent" style="position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999">
  <div style="background:#fff;padding:20px">We use cookies. <button onclick="this.closest('#cookie-consent').remove()">Accept All</button></div></div>
<nav><button>Inventory</button><ul class="mega" style="display:none">
  <li><a href="/modal_iframe/specials/new/">New Specials</a></li>
  <li><a href="/modal_iframe/used/">Used Inventory</a></li>
  <li><a href="/modal_iframe/new-vehicles/">New Vehicles</a></li></ul></nav>
<h1>Mock Toyota</h1><footer>1234 Main St, Naperville, IL 60540. Thank you for visiting our dealership.</footer>"""),
    "/modal_iframe/new-vehicles/": srp("modal_iframe", ["/modal_iframe/new/2026-toyota-camry-se/"], lazy=True),
    "/modal_iframe/new/2026-toyota-camry-se/": page("2026 Camry", """
<h1>2026 Toyota Camry SE</h1><button id="cta" onclick="document.getElementById('m').style.display='block'">Check Availability</button>
<div id="m" role="dialog" style="display:none;position:fixed;top:40px;left:40px;width:600px;height:500px;background:#fff">
  <iframe src="/modal_iframe/lead-form.html" style="width:100%;height:100%;border:0"></iframe></div>
<footer>Naperville, IL 60540. Thank you for visiting our dealership.</footer>"""),
    "/modal_iframe/lead-form.html": page("Lead", inline_form("modal_iframe", """
  <input name="fullName" placeholder="Full Name" required>
  <input name="emailAddress" placeholder="Email Address" required>
  <input name="phoneNumber" placeholder="Phone Number" required>""",
        "if (r.ok) document.body.innerHTML = '<p>Your request has been submitted successfully.</p>';", "Submit")),
}

# 3. shadow_react: form inside open shadow DOM, submit disabled until input
#    events fire (controlled component), off-screen honeypot, ZIP in footer ----
SITES["shadow_react"] = {
    "/shadow_react/": page("Mock Ford", """<a href="/shadow_react/inventory/new/">Shop New</a>
<a href="/shadow_react/inventory/used/">Shop Used</a><footer>500 Elm St, Dallas, TX 75201</footer>"""),
    "/shadow_react/inventory/new/": srp("shadow_react", [f"/shadow_react/inventory/{VIN1}/"]),
    f"/shadow_react/inventory/{VIN1}/": page("2026 F-150", """<h1>2026 Ford F-150</h1><lead-form></lead-form>
<script>
customElements.define('lead-form', class extends HTMLElement {
  connectedCallback() {
    const root = this.attachShadow({mode: 'open'});
    root.innerHTML = `<form id="f">
      <input name="first_name" placeholder="First Name"><input name="last_name" placeholder="Last Name">
      <input name="email" placeholder="Email"><input name="phone" placeholder="Phone">
      <input name="postal_code" placeholder="ZIP">
      <input name="hp_website" tabindex="-1" autocomplete="off" style="position:absolute;left:-9999px">
      <button type="submit" disabled>Get ePrice</button></form>`;
    const f = root.getElementById('f'), btn = f.querySelector('button');
    const state = {};  // React-style controlled state: only updated by input events
    f.querySelectorAll('input:not([name=hp_website])').forEach(i => i.addEventListener('input', () => {
      state[i.name] = i.value; btn.disabled = Object.values(state).filter(Boolean).length < 5; }));
    f.addEventListener('submit', async e => { e.preventDefault();
      const r = await sendLead(f, 'shadow_react');
      if (r.ok) root.innerHTML = '<p>Thanks! Your inquiry was received.</p>'; });
  }});
</script>"""),
}

# 4. captcha: submit triggers a human-verification challenge -------------------
SITES["captcha"] = {
    "/captcha/": page("Mock Chevy", '<a href="/captcha/new-inventory/">New Inventory</a>' + jsonld("75001")),
    "/captcha/new-inventory/": srp("captcha", [f"/captcha/vehicle-details/{VIN1}.htm"]),
    f"/captcha/vehicle-details/{VIN1}.htm": page("2026 Tahoe", "<h1>2026 Chevy Tahoe</h1>" + """
<form id="lead">""" + STD_FIELDS + """<button type="submit">Send</button></form><div id="cap"></div>
<script>document.getElementById('lead').addEventListener('submit', e => { e.preventDefault();
  document.getElementById('cap').innerHTML = '<div style="padding:20px;border:1px solid">Please verify you are human<br><input type=checkbox> I\\'m not a robot</div>'; });</script>"""),
}

# 5. false_positive: page already says "thank you"; lead API returns 500 --------
SITES["false_positive"] = {
    "/false_positive/": page("Mock Kia", '<a href="/false_positive/new-inventory/">New Inventory</a>' + jsonld("30301")
                             + "<footer>Thank you for choosing Mock Kia!</footer>"),
    "/false_positive/new-inventory/": srp("false_positive", [f"/false_positive/vehicle-details/{VIN1}.htm"]),
    f"/false_positive/vehicle-details/{VIN1}.htm": page("2026 Telluride", "<h1>2026 Kia Telluride</h1>"
        + "<p>Thank you for choosing Mock Kia! Received 3 new shipments this week.</p>"
        + inline_form("false_positive", STD_FIELDS,
                      "if (!r.ok) form.insertAdjacentHTML('afterend', '<p class=err>Something went wrong. Please try again.</p>');")),
}

# 6. sold_first: first vehicle is sold (no form), second has one ----------------
SITES["sold_first"] = {
    "/sold_first/": page("Mock Nissan", '<a href="/sold_first/new-vehicles/">New Vehicles</a>' + jsonld("85001")),
    "/sold_first/new-vehicles/": srp("sold_first", [f"/sold_first/vehicle-details/{VIN1}.htm",
                                                    f"/sold_first/vehicle-details/{VIN2}.htm"]),
    f"/sold_first/vehicle-details/{VIN1}.htm": page("Sold", "<h1>2026 Nissan Rogue</h1><p>This vehicle has been sold.</p>"),
    f"/sold_first/vehicle-details/{VIN2}.htm": page("2026 Rogue", "<h1>2026 Nissan Rogue</h1>"
        + inline_form("sold_first", STD_FIELDS, REPLACE_WITH_THANKS)),
}

# inline_nosubmit (mercedesdallas.com, 2026-12-17): the VDP has an inline form
# whose "button" is a styled <div> the tool can't use; the real lead form is
# behind "Check Availability".
SITES["inline_nosubmit"] = {
    "/inline_nosubmit/": page("Mock Mercedes", f"""{jsonld('75209')}<nav><a href="/inline_nosubmit/new-inventory/">New Inventory</a></nav>"""),
    "/inline_nosubmit/new-inventory/": srp("inline_nosubmit", [f"/inline_nosubmit/new/2027-mercedes-cle-{VIN1}.htm"]),
    f"/inline_nosubmit/new/2027-mercedes-cle-{VIN1}.htm": page("2027 CLE", """<h1>2027 Mercedes-Benz CLE 53</h1>
<form class="widget" onsubmit="return false"><input name="fn" placeholder="First Name"><input name="ln" placeholder="Last Name">
<input name="email" type="email" placeholder="Email"><input name="ph" type="tel" placeholder="Phone">
<div class="btn-like">Send</div></form>
<button onclick="document.getElementById('m').style.display='block'">Check Availability</button>
<div id="m" role="dialog" style="display:none">""" + inline_form("inline_nosubmit", STD_FIELDS, REPLACE_WITH_THANKS, "Submit") + "</div>"),
}

# waf_deeplink (covertchryslerdodgejeepram.com, 2026-12-17): homepage loads,
# but a jump to the inventory URL without a same-site Referer gets 403.
SITES["waf_deeplink"] = {
    "/waf_deeplink/": page("Mock CDJR", f"""{jsonld('78758')}<nav><a href="/waf_deeplink/new-inventory/">New Inventory</a></nav>"""),
    "/waf_deeplink/new-inventory/": srp("waf_deeplink", [f"/waf_deeplink/new/2026-jeep-grand-cherokee-{VIN1}.htm"]),
    f"/waf_deeplink/new/2026-jeep-grand-cherokee-{VIN1}.htm": page("2026 Grand Cherokee", "<h1>2026 Jeep Grand Cherokee L</h1>"
        + inline_form("waf_deeplink", STD_FIELDS, REPLACE_WITH_THANKS)),
}

# 7. waf: bot wall on the homepage (HTTP 403) -- handled in the server below ---

# 8. required_extras: required select + consent checkbox + 10-digit phone,
#    native HTML5 validation, confirmation by redirect to a thank-you URL -------
SITES["required_extras"] = {
    "/required_extras/": page("Mock Subaru", '<a href="/required_extras/new-inventory/">Browse New Inventory</a>' + jsonld("98101")),
    "/required_extras/new-inventory/": srp("required_extras", [f"/required_extras/vehicle-details/{VIN1}.htm"]),
    f"/required_extras/vehicle-details/{VIN1}.htm": page("2026 Outback", """<h1>2026 Subaru Outback</h1>
<form id="lead">
  <label for="a">First Name</label><input id="a" name="fname" required>
  <label for="b">Last Name</label><input id="b" name="lname" required>
  <label for="c">Email</label><input id="c" name="email" type="email" required>
  <label for="d">Phone</label><input id="d" name="phone" type="tel" maxlength="10" pattern="[0-9]{10}" required>
  <label for="e">Preferred Contact</label><select id="e" name="contactPref" required>
    <option value="">-- Select --</option><option value="phone">Phone</option><option value="email">Email</option></select>
  <label><input type="checkbox" name="agree" required> I agree to the terms</label>
  <button type="submit">Request Info</button>
</form>
<script>document.getElementById('lead').addEventListener('submit', async e => { e.preventDefault();
  const r = await sendLead(e.target, 'required_extras'); if (r.ok) location.href = '/required_extras/thank-you/'; });</script>"""),
    "/required_extras/thank-you/": page("Done", "<h1>We appreciate your interest</h1>"),
}

# 9. no_inventory: only used-car links, no new inventory anywhere -------------
SITES["no_inventory"] = {
    "/no_inventory/": page("Mock Used Lot", '<a href="/no_inventory/used-inventory/">Used Inventory</a> <a href="/no_inventory/service/">Service</a>'),
}

# 10. silent: POST succeeds, form vanishes, but no message is shown -----------
SITES["silent"] = {
    "/silent/": page("Mock Mazda", '<a href="/silent/new-inventory/">New Inventory</a>' + jsonld("97201")),
    "/silent/new-inventory/": srp("silent", [f"/silent/vehicle-details/{VIN1}.htm"]),
    f"/silent/vehicle-details/{VIN1}.htm": page("2026 CX-5", "<h1>2026 Mazda CX-5</h1>"
        + inline_form("silent", STD_FIELDS, "if (r.ok) form.style.display = 'none';")),
}


# ----------------------------------------------------------------------------
# Round 2 mocks: gaps from the 2026 failure-point checklist
# ----------------------------------------------------------------------------

# 11. cross_origin: CTA mounts an iframe served from a DIFFERENT origin
#     (another port), like a KBB/CarNow/Dealer.com widget. The parent page
#     cannot read its DOM; the tool must evaluate inside the frame itself.
SITES["cross_origin"] = {
    "/cross_origin/": page("Mock Hyundai", '<a href="/cross_origin/new-inventory/">New Inventory</a>' + jsonld("02101")),
    "/cross_origin/new-inventory/": srp("cross_origin", [f"/cross_origin/vehicle-details/{VIN1}.htm"]),
    f"/cross_origin/vehicle-details/{VIN1}.htm": page("2026 Tucson", """<h1>2026 Hyundai Tucson</h1>
<button onclick="const f=document.createElement('iframe');
  f.src='http://127.0.0.1:__XO_PORT__/cross_origin/widget.html';
  f.style='width:600px;height:400px;border:0';document.getElementById('slot').appendChild(f);">Get ePrice</button>
<div id="slot"></div>"""),
    "/cross_origin/widget.html": page("Widget", inline_form("cross_origin", STD_FIELDS,
        "if (r.ok) document.body.innerHTML = '<p>Thank you! A member of our team will contact you shortly.</p>';", "Get My Price")),
}

# 12. formless_graphql: React-style widget, NO <form> tag, hashed class names,
#     inputs labelled only by aria-label, hidden VIN context field, type=button
#     submit, GraphQL mutation that returns a leadId
FORMLESS_WIDGET = """
<div class="x9kL2 q_7Hh">
  <div class="Gh3_k"><input class="i8Lw1" aria-label="First name"></div>
  <div class="Gh3_k"><input class="i8Lw1" aria-label="Last name"></div>
  <div class="Gh3_k"><input class="i8Lw1" aria-label="Email address"></div>
  <div class="Gh3_k"><input class="i8Lw1" aria-label="Mobile phone"></div>
  <input type="hidden" class="vZ0" data-k="vin" value="%s">
  <button type="button" class="b7Tq_" id="go">Send Message</button>
  <div class="m3sG" aria-live="polite"></div>
</div>
<script>
document.getElementById('go').addEventListener('click', async () => {
  const v = Array.from(document.querySelectorAll('.i8Lw1')).map(i => i.value);
  const vin = document.querySelector('.vZ0').value;
  const body = {query: 'mutation CreateLead($in: LeadInput!){createLead(input:$in){leadId}}',
                variables: {in: {firstName: v[0], lastName: v[1], email: v[2], phone: v[3], vin}}};
  %s
});
</script>"""
GQL_SEND = """const r = await fetch('/%s/graphql', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  const j = await r.json();
  if (j.data) document.querySelector('.m3sG').innerText = 'Message sent! Confirmation #' + j.data.createLead.leadId;"""
SITES["formless_graphql"] = {
    "/formless_graphql/": page("Mock Kia Two", '<a href="/formless_graphql/new-vehicles/">New Vehicles</a>' + jsonld("80202")),
    "/formless_graphql/new-vehicles/": srp("formless_graphql", [f"/formless_graphql/vehicle-details/{VIN1}.htm"]),
    f"/formless_graphql/vehicle-details/{VIN1}.htm": page("2026 Sportage", "<h1>2026 Kia Sportage</h1>"
        + FORMLESS_WIDGET % (VIN1, GQL_SEND % "formless_graphql")),
}

# 13. fake_success: UI shows "Thank you" WITHOUT waiting for the API, which fails (500)
SITES["fake_success"] = {
    "/fake_success/": page("Mock VW", '<a href="/fake_success/new-inventory/">New Inventory</a>' + jsonld("19103")),
    "/fake_success/new-inventory/": srp("fake_success", [f"/fake_success/vehicle-details/{VIN1}.htm"]),
    f"/fake_success/vehicle-details/{VIN1}.htm": page("2026 Atlas", """<h1>2026 VW Atlas</h1>
<form id="lead">""" + STD_FIELDS + """<button type="submit">Send</button></form>
<script>document.getElementById('lead').addEventListener('submit', e => { e.preventDefault();
  sendLead(e.target, 'fake_success');   // fire and forget: never checks the response
  e.target.outerHTML = '<div>Thank you! We received your request.</div>'; });</script>"""),
}

# 14. fake_success_gql: GraphQL "200 OK" whose body carries errors (e.g. CRM dedupe)
SITES["fake_success_gql"] = {
    "/fake_success_gql/": page("Mock GMC", '<a href="/fake_success_gql/new-vehicles/">New Vehicles</a>' + jsonld("48201")),
    "/fake_success_gql/new-vehicles/": srp("fake_success_gql", [f"/fake_success_gql/vehicle-details/{VIN1}.htm"]),
    f"/fake_success_gql/vehicle-details/{VIN1}.htm": page("2026 Sierra", "<h1>2026 GMC Sierra</h1>"
        + FORMLESS_WIDGET % (VIN1, """await fetch('/fake_success_gql/graphql', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  document.querySelector('.m3sG').innerText = 'Thanks! Your inquiry was received.';""")),
}

# 15. hydration: SSR skeleton form (disabled inputs) is REPLACED by the live
#     form 1.5 s later; filling the skeleton would lose every value
SITES["hydration"] = {
    "/hydration/": page("Mock Jeep", '<a href="/hydration/new-inventory/">New Inventory</a>' + jsonld("37201")),
    "/hydration/new-inventory/": srp("hydration", [f"/hydration/vehicle-details/{VIN1}.htm"]),
    f"/hydration/vehicle-details/{VIN1}.htm": page("2026 Wrangler", """<h1>2026 Jeep Wrangler</h1>
<div id="root"><form class="skeleton">
  <input disabled placeholder="First Name"><input disabled placeholder="Last Name">
  <input type="email" disabled placeholder="Email"><input disabled placeholder="Phone"><input disabled placeholder="Zip">
  <button disabled>Send</button></form></div>
<script>setTimeout(() => { document.getElementById('root').innerHTML = """ + json.dumps(
        inline_form("hydration", STD_FIELDS, REPLACE_WITH_THANKS).split("<script>")[0]) + """;
  document.getElementById('lead').addEventListener('submit', async e => { e.preventDefault();
    const r = await sendLead(e.target, 'hydration');
    if (r.ok) e.target.outerHTML = '<div>Thank you! We received your request.</div>'; });
}, 1500);</script>"""),
}

# 16. zip_modal: location gate; inventory links only appear after a ZIP is entered
SITES["zip_modal"] = {
    "/zip_modal/": page("Mock Ram", jsonld("33101") + """
<div id="geo" class="location-modal" style="position:fixed;inset:0;background:#fff;z-index:99">
  <p>Enter your ZIP code to see local inventory</p>
  <input id="z" placeholder="ZIP Code"><button id="zb">Continue</button></div>
<nav id="nav"></nav>
<script>document.getElementById('zb').onclick = () => {
  if (!/^\\d{5}$/.test(document.getElementById('z').value)) return;
  document.getElementById('geo').remove();
  document.getElementById('nav').innerHTML = '<a href="/zip_modal/new-inventory/">New Inventory</a>'; };</script>"""),
    "/zip_modal/new-inventory/": srp("zip_modal", [f"/zip_modal/vehicle-details/{VIN1}.htm"]),
    f"/zip_modal/vehicle-details/{VIN1}.htm": page("2026 Ram 1500", "<h1>2026 Ram 1500</h1>"
        + inline_form("zip_modal", STD_FIELDS, REPLACE_WITH_THANKS)),
}


# ----------------------------------------------------------------------------
# Round 3 mocks: real-site behaviour seen on Dealer.com / DealerOn sites
# ----------------------------------------------------------------------------

# Analytics/chat beacons every 400 ms, so the page NEVER reaches "network
# idle" (like real dealer sites). Used to measure latency of wait strategies.
BEACON = """<script>setInterval(() => fetch('/chatty/beacon?t=' + Date.now()).catch(() => {}), 400);</script>"""

# 17. chatty: never network-idle; SRP skeleton cards replaced after 2 s
#     (DealerOn-style); VDP URL shape copied from beachford.com
CHATTY_VDP = f"/chatty/new-Virginia+Beach-2026-Ford-F+150-XLT-{VIN1}"
SITES["chatty"] = {
    "/chatty/": page("Mock Beach Ford", BEACON + """
<nav><a href="/chatty/searchnew.html">Search Inventory</a> <a href="/chatty/searchused.aspx">Search Inventory</a>
<a href="/chatty/new-ford-lease-deals-finance">New Ford offers</a></nav>
<footer>2717 Virginia Beach Blvd., Virginia Beach, VA 23452</footer>"""),
    "/chatty/searchnew.html": page("Search New", BEACON + """<div id="grid">
<svg class="skeleton" width="300" height="200"></svg><svg class="skeleton" width="300" height="200"></svg></div>
<script>setTimeout(() => { document.getElementById('grid').innerHTML =
  '<a href="__VDP__">2026 Ford F-150 XLT</a>'; }, 2000);</script>""".replace("__VDP__", CHATTY_VDP)),
    CHATTY_VDP: page("2026 F-150 XLT", BEACON + """<h1>2026 Ford F-150 XLT</h1>
<button onclick="document.getElementById('m').style.display='block'">Confirm Availability</button>
<div id="m" role="dialog" style="display:none;position:fixed;top:30px;left:30px;background:#fff;padding:20px">"""
        + inline_form("chatty", STD_FIELDS,
                      "if (r.ok) form.outerHTML = '<p>Thank you! A specialist will contact you shortly.</p>';", "Get Quote")
        + "</div>"),
}

# 18. botcheck: page refuses to render for obvious automation fingerprints
#     (navigator.webdriver, HeadlessChrome UA, UA/platform mismatch), the
#     cheap first checks Akamai/DataDome-style scripts run
BOTCHECK_JS = """<script>
(() => { const ua = navigator.userAgent, pf = navigator.platform;
  const bad = navigator.webdriver || /HeadlessChrome/.test(ua) ||
              (/Windows/.test(ua) !== /^Win/.test(pf)) || (/Macintosh/.test(ua) !== /^Mac/.test(pf));
  if (bad) { document.title = 'Access Denied';
    document.documentElement.innerHTML = '<body>Access Denied. You have been blocked.</body>'; } })();
</script>"""
SITES["botcheck"] = {
    "/botcheck/": page("Mock Lute Riley", BOTCHECK_JS + """
<nav><a href="/botcheck/new-inventory/index.htm">New Vehicles</a> <a href="/botcheck/promotions/new/index.htm">New Specials</a>
<a href="/botcheck/new-honda/accord.htm">Accord</a></nav><footer>1331 N Central Expy Richardson, TX 75080</footer>"""),
    "/botcheck/new-inventory/index.htm": page("New Inventory", BOTCHECK_JS
        + '<a href="/botcheck/new/Honda/2026-Honda-CR-V-a1233863ac18162841248f683dc69c70.htm">2026 Honda CR-V EX-L</a>'),
    "/botcheck/new/Honda/2026-Honda-CR-V-a1233863ac18162841248f683dc69c70.htm": page("2026 CR-V", BOTCHECK_JS
        + "<h1>2026 Honda CR-V EX-L</h1>"
        + inline_form("botcheck", STD_FIELDS, REPLACE_WITH_THANKS, "Get More Information")),
}


# 19. late_vdp: the VDP renders an empty shell; the inline form only appears
#     2.5 s after load and there is no CTA button to click (hydrating VDP)
SITES["late_vdp"] = {
    "/late_vdp/": page("Mock Acura", '<a href="/late_vdp/new-inventory/index.htm">New Vehicles</a>' + jsonld("60601")),
    "/late_vdp/new-inventory/index.htm": srp("late_vdp", [f"/late_vdp/new/Acura/2026-Acura-MDX-c5177264ac1839c94c8d3a4ac4f030f7.htm"]),
    "/late_vdp/new/Acura/2026-Acura-MDX-c5177264ac1839c94c8d3a4ac4f030f7.htm": page("2026 MDX", """<div id="app"></div>
<script>setTimeout(() => { document.getElementById('app').innerHTML = '<h1>2026 Acura MDX</h1>' + """
        + json.dumps(inline_form("late_vdp", STD_FIELDS, REPLACE_WITH_THANKS).split("<script>")[0]) + """;
  document.getElementById('lead').addEventListener('submit', async e => { e.preventDefault();
    const r = await sendLead(e.target, 'late_vdp');
    if (r.ok) e.target.outerHTML = '<div>Thank you! We received your request.</div>'; }); }, 2500);</script>"""),
}


# ----------------------------------------------------------------------------
# Round 4: --vehicle (find a specific car by name)
# ----------------------------------------------------------------------------
RIDGELINE_VDP = "/target_search/new/Honda/2026-Honda-Ridgeline-b2bdd277ac1828bf091d87012e193319.htm"

# 20. target_search (Lute Riley / Dealer.com style): the SRP shows other cars;
#     the Ridgeline only appears after typing in the site's keyword search box
SITES["target_search"] = {
    "/target_search/": page("Mock Lute Riley", """<nav><a href="/target_search/new-inventory/index.htm">New Vehicles</a>
<a href="/target_search/promotions/new/index.htm">New Specials</a></nav><footer>1331 N Central Expy Richardson, TX 75080</footer>"""),
    "/target_search/new-inventory/index.htm": page("New Inventory", """
<input type="text" id="kw" placeholder="Search by keyword" aria-label="Search inventory">
<div id="grid">
  <a href="/target_search/new/Honda/2026-Honda-CR-V-a1233863ac18162841248f683dc69c70.htm">2026 Honda CR-V EX-L</a>
  <a href="/target_search/new/Honda/2026-Honda-Pilot-0689a75fac18168a1686c879a95dd05d.htm">2026 Honda Pilot Elite</a>
</div>
<script>
const all = [["__RIDGE__", "2026 Honda Ridgeline RTL Truck Crew Cab"],
             ["/target_search/new/Honda/2026-Honda-Ridgeline-c9bebf59ac184f944c6da184e81174e6.htm", "2026 Honda Ridgeline Sport"]];
document.getElementById('kw').addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  const q = e.target.value.toLowerCase().split(/\\s+/);
  setTimeout(() => { document.getElementById('grid').innerHTML = all
      .filter(([u, t]) => q.every(w => ['truck','crew','cab'].includes(w) || t.toLowerCase().includes(w)))
      .map(([u, t]) => `<a href="${u}">${t}</a>`).join(' ') || 'No results'; }, 800);
});
</script>""".replace("__RIDGE__", RIDGELINE_VDP)),
    RIDGELINE_VDP: page("2026 Ridgeline RTL", """<h1>2026 Honda Ridgeline RTL Truck Crew Cab</h1>
<button onclick="document.getElementById('m').style.display='block'">Get More Information</button>
<div id="m" role="dialog" style="display:none;position:fixed;top:30px;left:30px;background:#fff;padding:20px">"""
        + inline_form("target_search", STD_FIELDS, REPLACE_WITH_THANKS, "Send") + "</div>"),
}

# 21. target_visible (Beach Ford / DealerOn style): Bronco AND Bronco Sport on the
#     same SRP; asking for "Bronco Sport" must never open a plain Bronco
SITES["target_visible"] = {
    "/target_visible/": page("Mock Beach Ford", """<nav><a href="/target_visible/searchnew.html">Search Inventory</a>
<a href="/target_visible/searchused.aspx">Search Inventory</a></nav><footer>2717 Virginia Beach Blvd., Virginia Beach, VA 23452</footer>"""),
    "/target_visible/searchnew.html": page("Search New", """
<a href="/target_visible/new-Virginia+Beach-2026-Ford-Bronco-Big+Bend-1FMDE1BH0TLA12345">2026 Ford Bronco Big Bend</a>
<a href="/target_visible/new-Virginia+Beach-2026-Ford-Escape-Active-1FMCU9GN0TUA12345">2026 Ford Escape Active</a>
<a href="/target_visible/new-Virginia+Beach-2026-Ford-Bronco+Sport-Big+Bend-3FMCR9BN8TRE54982">2026 Ford Bronco Sport Big Bend</a>"""),
    "/target_visible/new-Virginia+Beach-2026-Ford-Bronco-Big+Bend-1FMDE1BH0TLA12345": page("Bronco",
        "<h1>2026 Ford Bronco Big Bend</h1>" + inline_form("target_visible_wrong_car", STD_FIELDS, REPLACE_WITH_THANKS)),
    "/target_visible/new-Virginia+Beach-2026-Ford-Bronco+Sport-Big+Bend-3FMCR9BN8TRE54982": page("Bronco Sport", """
<h1>2026 Ford Bronco Sport Big Bend</h1>
<button onclick="document.getElementById('m').style.display='block'">Confirm Availability</button>
<div id="m" role="dialog" style="display:none;position:fixed;top:30px;left:30px;background:#fff;padding:20px">"""
        + inline_form("target_visible", STD_FIELDS,
                      "if (r.ok) form.outerHTML = '<p>Thank you! A specialist will contact you shortly.</p>';", "Get Quote") + "</div>"),
}

# 22. target_missing: the requested car is not in stock anywhere
SITES["target_missing"] = {
    "/target_missing/": page("Mock Lute Riley 2", '<a href="/target_missing/new-inventory/index.htm">New Vehicles</a>'),
    "/target_missing/new-inventory/index.htm": page("New Inventory", """<input type="search" placeholder="Search">
<a href="/target_missing/new/Honda/2026-Honda-CR-V-a1233863ac18162841248f683dc69c70.htm">2026 Honda CR-V EX-L</a>"""),
}

ROUTES = {path: html for site in SITES.values() for path, html in site.items()}


class Handler(BaseHTTPRequestHandler):
    leads = []  # every lead POST received, for assertions
    xo_port = None  # port of the second-origin server (cross_origin mock)

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="text/html"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/chatty/beacon":
            return self._send(204 if False else 200, "", "text/plain")
        if path.startswith("/waf_deeplink/new-inventory") and "/waf_deeplink/" not in (self.headers.get("Referer") or ""):
            return self._send(403, "<html><head><title>Access Denied</title></head><body>Access Denied.</body></html>")
        if path.startswith("/waf_deeplink/new/") and "/waf_deeplink/new-inventory" not in (self.headers.get("Referer") or ""):
            return self._send(403, "<html><head><title>Access Denied</title></head><body>Access Denied.</body></html>")
        if path.startswith("/waf/"):
            return self._send(403, "<html><head><title>Access Denied</title></head><body>Access Denied. Reference #18.</body></html>")
        html = ROUTES.get(path) or ROUTES.get(path.rstrip("/") + "/")
        if html is None:
            return self._send(404, "<html><body>Not found</body></html>")
        self._send(200, html.replace("__XO_PORT__", str(Handler.xo_port)))

    def do_POST(self):
        site = self.path.strip("/").split("/")[0]
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        Handler.leads.append({"site": site, "data": payload})
        if site in ("false_positive", "fake_success"):
            return self._send(500, '{"error":"crm unavailable"}', "application/json")
        if site == "fake_success_gql":
            return self._send(200, '{"errors":[{"message":"duplicate lead suppressed"}]}', "application/json")
        if site == "formless_graphql":
            return self._send(200, '{"data":{"createLead":{"leadId":"GQL-7781"}}}', "application/json")
        self._send(200, '{"ok":true,"leadId":"L-1001"}', "application/json")


def start(port=0):
    # A second server on another port = a different ORIGIN for the
    # cross-origin iframe mock. (Using "localhost" vs "127.0.0.1" instead is
    # blocked by Chrome's Local Network Access checks in some setups.)
    if not Handler.xo_port:
        xo = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=xo.serve_forever, daemon=True).start()
        Handler.xo_port = xo.server_address[1]
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    s = start(8765)
    print("Mock dealer sites:")
    for name in list(SITES) + ["waf"]:
        print(f"  http://127.0.0.1:8765/{name}/")
    threading.Event().wait()