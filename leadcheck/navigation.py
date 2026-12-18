"""Homepage -> new inventory (SRP) -> vehicle details page (VDP).

Scoring functions are pure (unit-tested). Browser helpers wrap them.
"""
import re
from urllib.parse import urljoin, urlparse

from . import config as C

# JS: every anchor with its absolute href and text, including links hidden
# inside closed mega-menus (textContent ignores visibility).
LINKS_JS = """
() => Array.from(document.querySelectorAll('a[href]')).map(a => ({
  href: a.href,
  text: (a.textContent || a.getAttribute('aria-label') || a.title || '').replace(/\\s+/g,' ').trim().slice(0,120),
}))
"""


class BlockedError(Exception):
    """Raised when a bot wall / WAF stops navigation."""


def site_root(url: str) -> str:
    host = urlparse(url).hostname or ""
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def score_inventory_link(href: str, text: str, base_url: str) -> int:
    href_l, text_l = href.lower(), text.lower()
    if not href_l.startswith("http") or href_l.startswith(("mailto", "tel", "javascript")):
        return -999
    path = urlparse(href_l).path + "?" + urlparse(href_l).query
    score = 0
    if C.NEW_TEXT.search(text_l):
        score += 50
    if C.NEW_HREF.search(path):
        score += 40
    if "inventory" in path or "inventory" in text_l:
        score += 10
    if C.NOT_NEW.search(path) or C.NOT_NEW.search(text_l):
        score -= 80
    if site_root(href) != site_root(base_url):
        score -= 30
    return score


def rank_inventory_links(links, base_url, limit=4):
    scored = {}
    for link in links:
        href = link["href"].split("#")[0]
        s = score_inventory_link(href, link.get("text", ""), base_url)
        if s >= 40 and s > scored.get(href, -999):
            scored[href] = s
    return [h for h, _ in sorted(scored.items(), key=lambda kv: -kv[1])][:limit]


def is_vdp_url(href: str) -> bool:
    p = urlparse(href)
    path = p.path + "?" + p.query
    if C.NOT_VDP.search(path):
        return False
    for vin in C.VIN.findall(path):
        if re.search(r"\d", vin) and re.search(r"[a-z]", vin, re.I):
            return True
    return bool(C.VDP_HREF.search(path))


def rank_vehicle_links(links, base_url, extra=()):
    seen, out = set(), []
    for href in list(extra) + [l["href"] for l in links]:
        href = urljoin(base_url, href).split("#")[0]
        if href in seen or site_root(href) != site_root(base_url):
            continue
        seen.add(href)
        if is_vdp_url(href):
            out.append(href)
    # Prefer links that mention "new" (some SRPs mix in used cars).
    return sorted(out, key=lambda h: 0 if "new" in h.lower() else 1)


# ------------------------------------------------------------ browser helpers

def settle(page, ms=5000):
    """Wait for the page to quiet down without failing on chatty sites."""
    try:
        page.wait_for_load_state("networkidle", timeout=ms)
    except Exception:
        pass


def goto(page, url, referer=None):
    resp = page.goto(url, wait_until="domcontentloaded", referer=referer)
    settle(page, C.NAV_SETTLE_MS)  # short: chatty pages never go idle
    check_blocked(page, resp.status if resp else None)
    return resp


CLICK_LINK_JS = """(url) => {
  const want = new URL(url, location.href).href.replace(/#.*$/, '');
  const a = Array.from(document.querySelectorAll('a[href]')).find(a => a.href.replace(/#.*$/, '') === want);
  if (!a) return false;
  a.setAttribute('data-lc-nav', '1');
  return true;
}"""


def click_through(page, home, url):
    """WAF fallback (covertchryslerdodgejeepram.com, 2026-12-17): some
    firewalls 403 a direct jump to a deep URL but allow the same page when a
    person clicks to it. Reload the homepage, pause like a reader, click the
    real link. Raises BlockedError if the firewall still says no."""
    import random
    goto(page, home)
    page.mouse.move(random.randint(200, 600), random.randint(200, 500), steps=8)
    page.wait_for_timeout(random.randint(2500, 4000))
    if not page.evaluate(CLICK_LINK_JS, url):
        return None
    link = page.locator('[data-lc-nav="1"]').first
    with page.expect_navigation(wait_until="domcontentloaded", timeout=20000) as nav_info:
        try:
            link.scroll_into_view_if_needed(timeout=3000)
            link.click(timeout=5000)
        except Exception:  # hidden in a closed mega-menu
            link.evaluate("a => a.click()")
    resp = nav_info.value
    settle(page, C.NAV_SETTLE_MS)
    check_blocked(page, resp.status if resp else None)
    return resp


def check_blocked(page, status=None):
    if status in (403, 429):
        raise BlockedError(f"HTTP {status} on {page.url}")
    for _ in range(3):  # Cloudflare "Just a moment" pages often clear by themselves
        try:
            title = page.title()
            body = page.evaluate("() => (document.body ? document.body.innerText : '').slice(0, 600)")
        except Exception:
            return
        short_page = len(body) < 600
        if C.WAF_TEXT.search(title) or (short_page and C.WAF_TEXT.search(body)):
            page.wait_for_timeout(4000)
            continue
        return
    raise BlockedError(f"Bot wall on {page.url}: {title!r}")


DISMISS_JS = """
([dismissRe, chatRe]) => {
  const re = new RegExp(dismissRe, 'i'), chat = new RegExp(chatRe, 'i');
  let n = 0;
  const visible = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const inOverlay = el => { for (let p = el; p && p !== document.body; p = p.parentElement) {
      const s = getComputedStyle(p); const id = (p.id + ' ' + p.className).toString().toLowerCase();
      if (s.position === 'fixed' || s.position === 'sticky' || p.getAttribute('role') === 'dialog' ||
          /cookie|consent|gdpr|privacy|modal|popup|overlay|banner|promo|newsletter/.test(id)) return true; }
    return false; };
  for (const el of document.querySelectorAll('button, a, [role=button], .close, [aria-label]')) {
    const label = (el.innerText || el.getAttribute('aria-label') || el.title || '').trim();
    if (label.length <= 25 && re.test(label) && visible(el) && inOverlay(el)) { el.click(); n++; }
  }
  for (const el of document.querySelectorAll('body *')) {
    const id = ((el.id || '') + ' ' + (el.className || '')).toString();
    if (chat.test(id) && getComputedStyle(el).position === 'fixed') { el.style.display = 'none'; n++; }
  }
  return n;
}
"""


def dismiss_overlays(page):
    """Click accept/close on cookie banners and promo modals; hide chat widgets."""
    total = 0
    for _ in range(2):
        try:
            n = page.evaluate(DISMISS_JS, [C.DISMISS_TEXT, C.CHAT_WIDGETS])
        except Exception:
            n = 0
        total += n
        if not n:
            break
        page.wait_for_timeout(600)
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    return total


def all_links(page):
    try:
        return page.evaluate(LINKS_JS)
    except Exception:
        return []


def wait_for_vehicle_links(page, extra_urls_fn=lambda: (), max_s=None):
    """Wait for REAL vehicle links (VIN / VDP path), not for page load.
    SPA SRPs (DealerOn, Dealer.com) show skeleton cards long after
    domcontentloaded. Returns as soon as links appear; scrolls if they don't."""
    import time
    max_s = max_s or C.VEHICLE_WAIT_S
    start = time.time()
    scrolled, polls = 0, 0
    while True:
        # JSON-LD needs the full HTML: cheap to skip on most polls
        extra = extra_urls_fn() if polls % 5 == 4 else ()
        polls += 1
        vehicles = rank_vehicle_links(all_links(page), page.url, extra)
        if vehicles:
            return vehicles, round(time.time() - start, 1)
        elapsed = time.time() - start
        if elapsed >= max_s:
            return [], round(elapsed, 1)
        if elapsed > 2 + scrolled * 2:  # lazy grids: scroll every ~2 s
            page.mouse.wheel(0, 2500)
            scrolled += 1
        page.wait_for_timeout(400)


def load_lazy_content(page, rounds=4):
    """Scroll to trigger lazy-loaded / infinite-scroll vehicle cards."""
    for _ in range(rounds):
        page.mouse.wheel(0, 2500)
        page.wait_for_timeout(700)
    settle(page, 3000)


ZIP_MODAL_JS = r"""
() => {
  const out = [];
  window.__lcZip = window.__lcZip || 0;
  for (const el of document.querySelectorAll('input')) {
    const hay = [el.name, el.id, el.placeholder, el.getAttribute('aria-label')].join(' ');
    const r = el.getBoundingClientRect();
    if (!/zip|postal/i.test(hay) || r.width < 2 || r.height < 2 || el.closest('[data-lc-form]')) continue;
    let gate = null;
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const s = getComputedStyle(p), id = (p.id + ' ' + p.className).toString();
      if (s.position === 'fixed' || p.getAttribute('role') === 'dialog' || /modal|location|geo|zip/i.test(id)) { gate = p; break; }
    }
    if (!gate) continue;
    el.setAttribute('data-lc-zip', String(++window.__lcZip));
    const btn = Array.from(gate.querySelectorAll('button, input[type=submit], a'))
      .find(b => /continue|go|submit|save|apply|confirm|set|search|update|view/i.test(b.innerText || b.value || ''));
    if (btn) btn.setAttribute('data-lc-zipbtn', el.getAttribute('data-lc-zip'));
    out.push(el.getAttribute('data-lc-zip'));
  }
  return out;
}
"""


def handle_location_modal(page, zip_code):
    """Fill 'Enter your ZIP to see local inventory' gates with the dealer's ZIP."""
    if not zip_code:
        return False
    try:
        ids = page.evaluate(ZIP_MODAL_JS)
    except Exception:
        return False
    for zid in ids[:1]:
        try:
            box = page.locator(f'[data-lc-zip="{zid}"]').first
            box.fill(zip_code)
            btn = page.locator(f'[data-lc-zipbtn="{zid}"]')
            if btn.count():
                btn.first.click(timeout=3000)
            else:
                box.press("Enter")
            page.wait_for_timeout(1500)
            settle(page, 3000)
            return True
        except Exception:
            continue
    return False


# ------------------------------------------------------------ target vehicle (--vehicle)

def normalize(text: str) -> str:
    """'2026-Ford-Bronco+Sport' / 'Bronco%20Sport' -> '2026 ford bronco sport'."""
    text = text.lower().replace("%20", " ")
    return " ".join(re.split(r"[\s+\-_/.,|()]+", text)).strip()


def query_parts(query: str):
    """Split a vehicle name into required and optional words.
    Required: the year(s) and the model (2nd non-year word: '2026 Honda
    Ridgeline RTL' -> ridgeline). Everything else only adds score, so
    'Bronco Sport' beats 'Bronco' but trim words never block a match."""
    words = normalize(query).split()
    years = [w for w in words if re.fullmatch(r"(19|20)\d\d", w)]
    names = [w for w in words if w not in years]
    model = names[1] if len(names) >= 2 else (names[0] if names else None)
    required = years + ([model] if model else [])
    return words, required


def score_vehicle_match(href: str, text: str, query: str) -> int:
    """-1 if a required word is missing, else the number of query words found
    in the link text + URL (whole words). Pure function, unit-tested."""
    words, required = query_parts(query)
    hay = set(normalize(f"{text} {urlparse(href).path}").split())
    if any(r not in hay for r in required):
        return -1
    return sum(w in hay for w in words)


def match_vehicles(links, query, base_url):
    scored = {}
    for l in links:
        href = urljoin(base_url, l["href"]).split("#")[0]
        if site_root(href) != site_root(base_url) or not is_vdp_url(href):
            continue
        s = score_vehicle_match(href, l.get("text", ""), query)
        if s >= 0 and s > scored.get(href, (-1, ""))[0]:
            scored[href] = (s, l.get("text", ""))
    if not scored:
        return []
    # Keep only the best-matching group: asked for "Bronco Sport", a plain
    # "Bronco" (fewer words matched) must never be used as a fallback.
    best = max(v[0] for v in scored.values())
    ranked = sorted(((h, v) for h, v in scored.items() if v[0] == best),
                    key=lambda kv: len(normalize(kv[1][1]).split()))  # tie: shorter title first
    return [h for h, _ in ranked]


SEARCH_BOX_JS = """([inputRe, toggleRe]) => {
  const ir = new RegExp(inputRe, 'i'), tr = new RegExp(toggleRe, 'i');
  const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const hay = el => [el.type, el.name, el.id, el.placeholder, el.getAttribute('aria-label'), el.title].join(' ');
  const box = Array.from(document.querySelectorAll('input')).find(el =>
    vis(el) && !el.closest('[data-lc-form]') && (el.type === 'search' || ir.test(hay(el)))
    && !/zip|postal|email|phone|first|last|name/i.test(hay(el)));
  if (box) { box.setAttribute('data-lc-search', '1'); return 'box'; }
  const toggle = Array.from(document.querySelectorAll('button, a, [role=button]')).find(el =>
    vis(el) && tr.test((el.innerText || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.title || '')));
  if (toggle) { toggle.setAttribute('data-lc-search-toggle', '1'); return 'toggle'; }
  return null;
}"""


def _poll_matches(page, query, seconds):
    import time
    end = time.time() + seconds
    while True:
        try:
            page.wait_for_load_state("domcontentloaded", timeout=3000)
        except Exception:
            pass
        found = match_vehicles(all_links(page), query, page.url)
        if found or time.time() >= end:
            return found
        page.wait_for_timeout(400)


def find_target_vehicle(page, query, log):
    """Find a specific vehicle by name: visible cards -> site search box ->
    keyword URL parameters. Returns (vdp_urls, how)."""
    found = _poll_matches(page, query, 3)
    if found:
        return found, "visible on inventory page"
    srp_url = page.url
    # Site search box (type the name, press Enter), opening it first if collapsed
    for _ in range(2):
        try:
            kind = page.evaluate(SEARCH_BOX_JS, [C.SEARCH_INPUT, C.SEARCH_TOGGLE])
        except Exception:
            kind = None
        if kind == "toggle":
            try:
                page.locator('[data-lc-search-toggle="1"]').first.click(timeout=3000)
                page.wait_for_timeout(800)
            except Exception:
                break
            continue
        if kind == "box":
            try:
                box = page.locator('[data-lc-search="1"]').first
                box.click(timeout=3000)
                box.fill("")
                box.press_sequentially(query, delay=40)
                box.press("Enter")
                found = _poll_matches(page, query, 12)
                if found:
                    return found, f"site search box ('{query}')"
            except Exception as e:
                log("vehicle", False, f"search box failed: {str(e).splitlines()[0][:80]}")
        break
    # Keyword URL parameters (best effort; parameter names vary by platform)
    from urllib.parse import quote_plus
    for param in C.SEARCH_PARAMS:
        sep = "&" if "?" in srp_url else "?"
        try:
            goto(page, f"{srp_url}{sep}{param}={quote_plus(query)}")
        except BlockedError:
            raise
        except Exception:
            continue
        found = _poll_matches(page, query, 6)
        if found:
            return found, f"URL search ?{param}="
    return [], "not found on inventory page, site search or URL search"