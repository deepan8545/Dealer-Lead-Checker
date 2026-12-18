"""Find, open and fill the lead form on a vehicle details page.

Works across the main page, every iframe, and open shadow DOM. Elements we
act on are tagged with data-lc-* attributes so Playwright locators (which
pierce open shadow roots) can target them reliably.
"""
import random
import re

from . import config as C

# Shared JS helpers: deep traversal (through open shadow roots) + visibility.
JS_PRELUDE = r"""
const deep = (root, out = []) => {
  for (const el of root.querySelectorAll('*')) { out.push(el); if (el.shadowRoot) deep(el.shadowRoot, out); }
  return out;
};
const up = el => el.parentElement || (el.getRootNode && el.getRootNode().host) || null;
const visible = el => {
  if (!el || !el.getBoundingClientRect) return false;
  const r = el.getBoundingClientRect(), s = getComputedStyle(el);
  if (r.width < 2 || r.height < 2 || s.visibility === 'hidden' || s.display === 'none' || +s.opacity === 0) return false;
  if (r.right < 0 || r.bottom < 0 || r.left > innerWidth * 3) return false;
  return true;
};
const attrs = el => [el.name, el.id, el.placeholder, el.getAttribute('aria-label'),
                     el.getAttribute('autocomplete'), el.getAttribute('data-name')].filter(Boolean).join(' ');
const labelOf = el => {
  let t = '';
  if (el.labels && el.labels.length) t = el.labels[0].innerText;
  const lb = el.getAttribute('aria-labelledby');
  if (!t && lb) { const n = el.getRootNode().getElementById && el.getRootNode().getElementById(lb); if (n) t = n.innerText; }
  for (let p = up(el), i = 0; !t && p && i < 3; p = up(p), i++) {
    const l = p.querySelector && p.querySelector('label'); if (l) t = l.innerText;
  }
  return (t || '').replace(/\s+/g, ' ').trim().slice(0, 80);
};
const isSubmitLike = (el, re) => {
  if (!visible(el)) return false;
  if (el.tagName === 'INPUT') return /submit|image/.test(el.type) || (el.type === 'button' && re.test(el.value || ''));
  if (el.tagName === 'BUTTON') return el.type === 'submit' || re.test(el.innerText || '');
  if (el.getAttribute && el.getAttribute('role') === 'button') return re.test(el.innerText || '');
  return false;
};
"""

FIND_FORMS_JS = "(submitRe) => {" + JS_PRELUDE + r"""
  const re = new RegExp(submitRe, 'i');
  window.__lcForm = window.__lcForm || 0;
  const fieldsIn = c => deep(c).filter(e => /^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName)
      && !/hidden|submit|button|image|reset/.test(e.type || '') && visible(e));
  const out = [], seen = new Set();
  const emails = deep(document).filter(e => e.tagName === 'INPUT' && visible(e) &&
      (e.type === 'email' || /e-?mail/i.test(attrs(e) + ' ' + labelOf(e))));
  for (const email of emails) {
    let c = null;
    for (let p = up(email); p && p !== document.documentElement; p = up(p)) {
      if (p.tagName === 'FORM') { c = p; break; }
      if (p.nodeType === 1 && fieldsIn(p).length >= 3 && deep(p).some(b => isSubmitLike(b, re))) { c = p; break; }
    }
    if (!c || seen.has(c)) continue;
    seen.add(c);
    const fields = fieldsIn(c);
    const hay = fields.map(f => attrs(f) + ' ' + labelOf(f)).join(' ');
    if (!c.getAttribute('data-lc-form')) c.setAttribute('data-lc-form', String(++window.__lcForm));
    out.push({ id: c.getAttribute('data-lc-form'), fields: fields.length,
      hasPhone: /phone|tel|mobile|cell/i.test(hay), hasName: /name/i.test(hay),
      hasSubmit: deep(c).some(b => isSubmitLike(b, re)),
      text: (c.innerText || '').replace(/\s+/g, ' ').slice(0, 160) });
  }
  return out;
}"""

FIELDS_JS = "(formId) => {" + JS_PRELUDE + r"""
  const c = deep(document).find(e => e.getAttribute && e.getAttribute('data-lc-form') === formId);
  if (!c) return [];
  window.__lcField = window.__lcField || 0;
  return deep(c).filter(e => /^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName)).map(e => {
    if (!e.getAttribute('data-lc-id')) e.setAttribute('data-lc-id', String(++window.__lcField));
    const r = e.getBoundingClientRect();
    return { lcid: e.getAttribute('data-lc-id'), tag: e.tagName.toLowerCase(), type: (e.type || '').toLowerCase(),
      name: e.name || '', id: e.id || '', attrs: attrs(e), label: labelOf(e),
      required: e.required || e.getAttribute('aria-required') === 'true' || /\*\s*$/.test(labelOf(e)),
      visible: visible(e), value: e.value || '', checked: !!e.checked, maxlength: e.maxLength > 0 ? e.maxLength : null,
      tabindex: e.getAttribute('tabindex'), offscreen: r.left < -500 || r.top < -500,
      options: e.tagName === 'SELECT' ? Array.from(e.options).map(o => ({ value: o.value, text: o.text.trim() })) : [] };
  });
}"""

CTA_JS = "([pattern, exclude]) => {" + JS_PRELUDE + r"""
  const re = new RegExp(pattern, 'i'), ex = new RegExp(exclude, 'i');
  window.__lcCta = window.__lcCta || 0;
  const out = [];
  for (const el of deep(document)) {
    if (!/^(A|BUTTON)$/.test(el.tagName) && !(el.getAttribute && el.getAttribute('role') === 'button')
        && !(el.tagName === 'INPUT' && el.type === 'button')) continue;
    // Dedupe: dealer buttons often repeat the same text in innerText, aria-label and title.
    const parts = [el.innerText || el.value || '', el.getAttribute('aria-label') || '', el.title || '']
      .map(s => s.replace(/\s+/g, ' ').trim()).filter(Boolean);
    const label = [...new Set(parts)].join(' ');
    if (label.length > 60 || !re.test(label) || ex.test(label) || !visible(el)) continue;
    if (!el.getAttribute('data-lc-cta')) el.setAttribute('data-lc-cta', String(++window.__lcCta));
    out.push({ id: el.getAttribute('data-lc-cta'), label });
  }
  return out.slice(0, 3);
}"""

HONEYPOT = re.compile(r"honey|hp_|_hp\b|trap|\bbot\b|leave.?(this.?)?blank|do.?not.?fill|fax|nickname|website|^url$", re.I)
# Optional checkboxes: tick only terms/privacy acknowledgements. Marketing,
# SMS and newsletter opt-ins are left unticked unless the form requires them.
CONSENT = re.compile(r"agree|terms|privacy|acknowledge|authori[sz]e|consent", re.I)
MARKETING_OPT_IN = re.compile(r"text|sms|marketing|promotion|newsletter|offers|deals|subscribe|e-?mail me", re.I)
PLACEHOLDER_OPTION = re.compile(r"select|choose|please|^-+|^\s*$", re.I)


def classify_field(meta: dict) -> str:
    """Map one input's metadata to a lead field. Pure function."""
    tag, typ = meta.get("tag", ""), meta.get("type", "")
    hay = f"{meta.get('attrs', '')} {meta.get('label', '')}".lower()
    ident = f"{meta.get('name', '')} {meta.get('id', '')}"
    if typ in ("hidden", "submit", "button", "image", "reset", "file", "password"):
        return "skip"
    if HONEYPOT.search(ident) and (not meta.get("visible") or meta.get("offscreen") or meta.get("tabindex") == "-1"):
        return "honeypot"
    if not meta.get("visible"):
        return "skip"
    if tag == "select":
        return "select"
    if typ == "checkbox":
        return "checkbox"
    if typ == "radio":
        return "radio"
    if tag == "textarea" or re.search(r"comment|message|question|note", hay):
        return "comments"
    if typ == "email" or re.search(r"e-?mail", hay):
        return "email"
    if typ == "tel" or re.search(r"phone|\btel\b|mobile|cell", hay):
        return "phone"
    if re.search(r"zip|postal", hay):
        return "zip"
    # Full name first: "fullName" contains the substring "lname".
    if re.search(r"full.?name|your.?name|customer.?name|contact.?name\b", hay):
        return "full"
    if re.search(r"first|(?<![a-z])f_?name|given", hay):
        return "first"
    if re.search(r"last|(?<![a-z])l_?name|surname|family", hay):
        return "last"
    if re.search(r"\bname\b", hay) and not re.search(r"company|dealer|user|vehicle|business|middle", hay):
        return "full"
    return "other"


def find_lead_form(page, require_submit=False):
    """Return (frame, form_id, info) for the best lead form, or None.
    require_submit: only forms with a submit button we can see."""
    best, best_score = None, 0
    for frame in page.frames:
        try:
            forms = frame.evaluate(FIND_FORMS_JS, C.SUBMIT_TEXT)
        except Exception:
            continue
        for f in forms:
            if f["fields"] < 3:  # newsletter boxes, search bars
                continue
            if require_submit and not f["hasSubmit"]:
                continue
            score = f["fields"] * 2 + 5 * f["hasPhone"] + 5 * f["hasName"] + 3 * f["hasSubmit"]
            if score > best_score:
                best, best_score = (frame, f["id"], f), score
    return best


def _any_cta(page):
    for frame in page.frames:
        for pattern in C.CTA_PATTERNS:
            try:
                if frame.evaluate(CTA_JS, [pattern, C.CTA_EXCLUDE.pattern]):
                    return True
            except Exception:
                continue
    return False


def _poll_for_form(page, skip=None):
    """After a CTA click, return as soon as a form with a submit button mounts
    (max FORM_WAIT_S). skip = the inline form we already rejected."""
    other = None
    for _ in range(int(C.FORM_WAIT_S / 0.4)):
        page.wait_for_timeout(400)
        found = find_lead_form(page, require_submit=True)
        if found:
            return found
        any_form = find_lead_form(page)
        if any_form and (any_form[0], any_form[1]) != skip:
            other = any_form
    return other


def open_lead_form(page, log):
    """Find an inline lead form, or click a CTA that reveals one.
    Retries for a few seconds: on hydrating VDPs neither the form nor its
    button exists right after navigation."""
    # An inline form with no visible submit button (mercedesdallas.com,
    # 2026-12-17) is kept only as a last resort: the CTA forms come first.
    inline = None
    for attempt in range(4):
        found = find_lead_form(page)
        if found and found[2]["hasSubmit"]:
            log("form", True, "inline form found")
            return found
        inline = inline or found
        if found or _any_cta(page) or attempt == 3:
            break
        page.wait_for_timeout(1200)
    skip = (inline[0], inline[1]) if inline else None
    for pattern in C.CTA_PATTERNS:
        for frame in page.frames:
            try:
                ctas = frame.evaluate(CTA_JS, [pattern, C.CTA_EXCLUDE.pattern])
            except Exception:
                continue
            for cta in ctas[:2]:
                try:
                    frame.locator(f'[data-lc-cta="{cta["id"]}"]').first.click(timeout=5000)
                except Exception:
                    try:  # covered by an overlay: JS click as fallback
                        frame.locator(f'[data-lc-cta="{cta["id"]}"]').first.evaluate("e => e.click()")
                    except Exception:
                        continue
                found = _poll_for_form(page, skip)
                if found:
                    log("form", True, f"opened via CTA '{cta['label'][:40]}'")
                    return found
    if inline:
        log("form", True, "inline form found (no submit button seen; no CTA form either)")
        return inline
    log("form", False, "no lead form inline or behind CTAs")
    return None


FORM_SIGNATURE_JS = "(formId) => {" + JS_PRELUDE + r"""
  const c = deep(document).find(e => e.getAttribute && e.getAttribute('data-lc-form') === formId);
  if (!c) return null;
  const f = deep(c).filter(e => /^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName) && !/hidden/.test(e.type || '') && visible(e));
  const busy = f.filter(e => e.disabled || e.readOnly || e.getAttribute('aria-busy') === 'true').length
             + deep(c).filter(e => e.getAttribute && /skeleton|placeholder-glow|shimmer|loading/i.test(String(e.className))).length;
  return { n: f.length, busy };
}"""


def wait_for_stable_form(page, frame, form_id, max_ms=8000):
    """Hydration guard: SSR/React forms often render disabled skeleton inputs
    first and swap in live ones later. Wait until the field set is unchanged
    across two polls and nothing is disabled/loading."""
    last, waited = None, 0
    while waited < max_ms:
        try:
            sig = frame.evaluate(FORM_SIGNATURE_JS, form_id)
        except Exception:
            sig = None
        if sig is None:  # node was replaced (skeleton swapped out): caller re-finds the form
            return False, waited
        if sig == last and sig["busy"] == 0:
            return True, waited
        last = sig
        page.wait_for_timeout(500)
        waited += 500
    return False, waited


def _type_into(loc, value):
    try:
        loc.scroll_into_view_if_needed(timeout=3000)
        loc.click(timeout=3000)
    except Exception:
        loc.focus()
    loc.fill("")
    if len(value) > 20:
        # Long free text (comments): fill in one go, then fire the events.
        # Saves ~2-3 s per run; key timing matters on contact fields, not here.
        loc.fill(value)
        loc.dispatch_event("input")
    else:
        # Typing key-by-key fires the input/keydown events React/Vue forms
        # listen for; .fill() alone can leave controlled state empty.
        loc.press_sequentially(value, delay=random.randint(*C.KEY_DELAY_MS))
    loc.dispatch_event("change")
    loc.dispatch_event("blur")


def fill_form(frame, form_id, zip_code, only_empty=False, qa_note=True, message=None):
    metas = frame.evaluate(FIELDS_JS, form_id)
    report = {"filled": {}, "skipped_honeypots": [], "unfilled_required": []}
    radio_done = set()
    for m in metas:
        kind = classify_field(m)
        loc = frame.locator(f'[data-lc-id="{m["lcid"]}"]').first
        if kind == "honeypot":
            report["skipped_honeypots"].append(m["name"] or m["id"])
            continue
        if kind == "skip" or (only_empty and m["value"] and kind not in ("checkbox", "radio")):
            continue
        if kind not in ("skip", "other"):
            frame.page.wait_for_timeout(random.randint(*C.FIELD_PAUSE_MS))  # human pacing between fields
        try:
            if kind in ("first", "last", "full", "email"):
                _type_into(loc, C.LEAD[kind])
                report["filled"][kind] = C.LEAD[kind]
            elif kind == "phone":
                value = C.LEAD["phone_digits"] if m["maxlength"] == 10 else C.LEAD["phone"]
                _type_into(loc, value)
                got = re.sub(r"\D", "", loc.input_value())
                if got[-10:] != C.LEAD["phone_digits"]:
                    loc.fill(C.LEAD["phone_digits"])  # input mask rejected our format
                report["filled"]["phone"] = loc.input_value()
            elif kind == "zip":
                if zip_code:
                    _type_into(loc, zip_code)
                    report["filled"]["zip"] = zip_code
                elif m["required"]:
                    report["unfilled_required"].append("zip (dealer ZIP not found)")
            elif kind == "comments":
                if not m["value"] and (m["required"] or qa_note):
                    text = message or C.QA_NOTE
                    _type_into(loc, text)
                    report["filled"]["comments"] = text
            elif kind == "select" and m["required"] and not m["value"]:
                opts = [o for o in m["options"] if o["value"] and not PLACEHOLDER_OPTION.search(o["text"])]
                pick = next((o for o in opts if re.search(r"e-?mail", o["text"], re.I)), opts[0] if opts else None)
                if pick:
                    loc.select_option(value=pick["value"])
                    report["filled"][f"select:{m['name'] or m['id']}"] = pick["text"]
            elif kind == "checkbox" and not m["checked"] and (
                    m["required"] or (CONSENT.search(m["label"] + m["attrs"]) and not MARKETING_OPT_IN.search(m["label"]))):
                loc.check(force=True)
                report["filled"][f"checkbox:{m['name'] or m['id']}"] = True
            elif kind == "radio" and m["required"] and m["name"] not in radio_done:
                loc.check(force=True)
                radio_done.add(m["name"])
                report["filled"][f"radio:{m['name']}"] = m.get("value")
            elif kind == "other" and m["required"] and not m["value"]:
                report["unfilled_required"].append(m["label"] or m["name"] or m["id"])
        except Exception as e:
            report["unfilled_required"].append(f"{kind}: {str(e).splitlines()[0][:80]}")
    return report