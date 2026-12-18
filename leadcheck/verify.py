"""Submit the lead form once and decide whether the site confirmed receipt.

Two independent layers of evidence:

  UI layer       NEW visible text that reads as a receipt (diffed against the
                 page before submit), or a redirect to a thank-you URL.
  Network layer  The lead request itself, identified by OUR email appearing in
                 the request body (so analytics/chat POSTs can't be mistaken
                 for it), plus its HTTP status and any confirmation id in the
                 response (leadId, confirmationNumber, ...). GraphQL-style
                 "200 OK with errors" and {"success": false} count as rejected.

Decision:
  UI yes + lead request accepted     -> CONFIRMED   (confidence high)
  UI yes + lead request not observed -> CONFIRMED   (confidence medium)
  UI yes + lead request rejected     -> FALSE_POSITIVE
  UI no                              -> blocked / failed / unconfirmed codes
"""
import json
import time

from . import config as C
from .forms import JS_PRELUDE

PAGE_TEXT_JS = "() => {" + JS_PRELUDE + r"""
  const out = [document.body ? document.body.innerText : ''];
  for (const el of deep(document)) if (el.shadowRoot)
    for (const c of el.shadowRoot.children) if (visible(c)) out.push(c.innerText || '');
  return out.join('\n');
}"""

FIND_SUBMIT_JS = "([formId, submitRe]) => {" + JS_PRELUDE + r"""
  const re = new RegExp(submitRe, 'i');
  const c = deep(document).find(e => e.getAttribute && e.getAttribute('data-lc-form') === formId);
  if (!c) return null;
  let cands = deep(c).filter(b => isSubmitLike(b, re));
  // <button form="id"> placed outside its <form>
  if (!cands.length && c.id) cands = deep(document).filter(b => b.getAttribute && b.getAttribute('form') === c.id && isSubmitLike(b, re));
  // Button rendered just outside the field container: look a few levels up.
  for (let p = up(c), i = 0; !cands.length && p && p !== document.body && i < 3; p = up(p), i++)
    cands = deep(p).filter(b => isSubmitLike(b, re));
  cands.sort((a, b) => (b.type === 'submit') - (a.type === 'submit'));
  const btn = cands[0];
  if (!btn) return null;
  btn.setAttribute('data-lc-submit', formId);
  return { label: (btn.innerText || btn.value || '').trim().slice(0, 40), disabled: !!btn.disabled || btn.getAttribute('aria-disabled') === 'true' };
}"""

FORM_STATE_JS = "(formId) => {" + JS_PRELUDE + r"""
  const c = deep(document).find(e => e.getAttribute && e.getAttribute('data-lc-form') === formId);
  if (!c) return { present: false, visible: false, invalid: [] };
  let invalid = c.tagName === 'FORM' && c.checkValidity && !c.checkValidity()
    ? Array.from(c.elements).filter(e => e.willValidate && !e.checkValidity()).map(e => e.name || e.id) : [];
  // Framework forms flag errors with aria-invalid instead of native validity.
  invalid = invalid.concat(deep(c).filter(e => e.getAttribute && e.getAttribute('aria-invalid') === 'true' && visible(e))
                                  .map(e => 'aria-invalid:' + (e.name || e.id || e.placeholder || e.tagName)));
  return { present: true, visible: visible(c), invalid: invalid.slice(0, 8) };
}"""

SUBMIT_DISABLED_JS = "(formId) => {" + JS_PRELUDE + r"""
  const b = deep(document).find(e => e.getAttribute && e.getAttribute('data-lc-submit') === formId);
  return !b || !!b.disabled || b.getAttribute('aria-disabled') === 'true';
}"""


def page_lines(page):
    lines = set()
    for frame in page.frames:
        try:
            text = frame.evaluate(PAGE_TEXT_JS)
        except Exception:
            continue
        for line in text.splitlines():
            line = " ".join(line.split()).lower()
            if line:
                lines.add(line)
    return lines


def captcha_visible(page, new_lines):
    for frame in page.frames:
        if C.CAPTCHA_FRAME.search(frame.url or ""):
            try:
                box = frame.frame_element().bounding_box()
                if box and box["height"] >= 100:
                    return f"captcha frame {frame.url[:60]}"
            except Exception:
                pass
    hit = next((l for l in new_lines if C.CAPTCHA_TEXT.search(l)), None)
    return f"captcha text: {hit[:60]}" if hit else None


def form_state(frame, form_id):
    try:
        return frame.evaluate(FORM_STATE_JS, form_id)
    except Exception:  # frame detached (iframe removed) = form gone
        return {"present": False, "visible": False, "invalid": []}


# ------------------------------------------------------------ network layer

def is_lead_body(body: str) -> bool:
    body = (body or "").lower()
    return any(m in body for m in C.LEAD_MARKERS)


def find_confirmation_id(obj):
    """Depth-first search of a JSON response for leadId / confirmationNumber / ..."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if C.CONFIRMATION_KEY.match(str(k)) and isinstance(v, (str, int)) and str(v).strip():
                return str(v)
        for v in obj.values():
            found = find_confirmation_id(v)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = find_confirmation_id(v)
            if found:
                return found
    return None


def body_rejects(data) -> str:
    """Reason a 2xx response body still means "rejected", or ''."""
    if not isinstance(data, dict):
        return ""
    if data.get("errors"):  # GraphQL returns 200 with an errors array
        return f"errors in body: {str(data['errors'])[:80]}"
    if data.get("success") is False or str(data.get("status", "")).lower() in ("error", "fail", "failed"):
        return f"body says failure: {str(data)[:80]}"
    return ""


class LeadNetwork:
    """Records POST/PUT/PATCH traffic and picks out the lead request."""

    def __init__(self, page):
        self.page = page
        self.calls = []       # every non-analytics write request
        self._pending = []    # (call dict, response) to read bodies later (not inside the event)
        self._is_lead = {}    # id(request) -> bool, decided when the request is SENT

    def __enter__(self):
        self.page.on("request", self._on_request)
        self.page.on("response", self._on_response)
        self.page.on("requestfailed", self._on_failed)
        return self

    def __exit__(self, *exc):
        for name, fn in (("request", self._on_request), ("response", self._on_response),
                         ("requestfailed", self._on_failed)):
            self.page.remove_listener(name, fn)

    def _on_request(self, req):
        if req.method in ("POST", "PUT", "PATCH") and not C.NOISE_HOSTS.search(req.url):
            try:
                self._is_lead[id(req)] = is_lead_body(req.post_data or "")
            except Exception:
                self._is_lead[id(req)] = False

    def _record(self, req, status):
        if req.method not in ("POST", "PUT", "PATCH") or C.NOISE_HOSTS.search(req.url):
            return None
        call = {"method": req.method, "status": status, "url": req.url[:200],
                "is_lead": self._is_lead.get(id(req), False)}
        self.calls.append(call)
        return call

    def _on_response(self, resp):
        call = self._record(resp.request, resp.status)
        if call and call["is_lead"]:
            call["doc_url"] = self.page.url  # document the response belongs to
            self._pending.append((call, resp))

    def _on_failed(self, req):
        call = self._record(req, 0)
        if call:
            call["failure"] = (req.failure or "")[:80]

    def lead(self):
        """Read response bodies now (safe outside the event loop) and return the lead call."""
        for call, resp in self._pending:
            if "body_checked" in call:
                continue
            call["body_checked"] = True
            # After a navigation (e.g. redirect to a thank-you page) Chrome
            # discards the old document's response bodies and resp.text()
            # never returns. Found on the required_extras mock; skip the body
            # then (status code is still recorded).
            if self.page.url != call.pop("doc_url", self.page.url):
                call["confirmation_id"], call["body_reject"] = None, ""
                call["body_note"] = "page navigated; body not readable"
                continue
            try:
                data = json.loads(resp.text()[:5000])
            except Exception:
                data = None
            call["confirmation_id"] = find_confirmation_id(data) if data is not None else None
            call["body_reject"] = body_rejects(data)
        leads = [c for c in self.calls if c["is_lead"]]
        return leads[-1] if leads else None


def lead_accepted(call):
    return call and 200 <= call["status"] < 400 and not call.get("body_reject")


def lead_rejected(call):
    return call and (call["status"] == 0 or call["status"] >= 400 or bool(call.get("body_reject")))


# ------------------------------------------------------------ main entry

def submit_and_verify(page, frame, form_id, timeout_s=15):
    """Click submit once. Returns (outcome, detail, evidence_dict)."""
    evidence = {"network": [], "success_text": None, "errors": [], "url_before": page.url,
                "lead_request": None, "confirmation_id": None, "confidence": None}
    baseline = page_lines(page)

    with LeadNetwork(page) as net:
        evidence["network"] = net.calls
        btn = frame.evaluate(FIND_SUBMIT_JS, [form_id, C.SUBMIT_TEXT])
        if not btn:
            return C.SUBMIT_FAILED, "no submit button in form", evidence
        evidence["submit_label"] = btn["label"]
        for _ in range(8):  # controlled forms enable the button after validation
            if not frame.evaluate(SUBMIT_DISABLED_JS, form_id):
                break
            page.wait_for_timeout(500)
        else:
            return C.SUBMIT_FAILED, "submit button stayed disabled", evidence

        loc = frame.locator(f'[data-lc-submit="{form_id}"]').first
        try:
            loc.hover(timeout=2000)  # a pointer path before the click, like a person
        except Exception:
            pass
        try:
            loc.click(timeout=5000)
        except Exception:
            loc.evaluate("e => e.click()")

        ui_hit = None
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            page.wait_for_timeout(500)
            # Reading the DOM while the page is navigating (e.g. redirect to a
            # thank-you page) can block, so check the URL first and let any
            # navigation finish before evaluating.
            if page.url != evidence["url_before"] and C.SUCCESS_URL.search(page.url):
                ui_hit = f"url:{page.url}"
                break
            try:
                page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
            new = page_lines(page) - baseline
            ok = next((l for l in new if C.SUCCESS_TEXT.search(l) and len(l) < 300), None)
            if ok:
                ui_hit = ok
                break
            cap = captcha_visible(page, new)
            if cap:
                return C.BLOCKED_CAPTCHA, cap, evidence
            state = form_state(frame, form_id)
            if state["invalid"]:
                page.wait_for_timeout(1000)
                return C.FAILED_VALIDATION, f"validation blocked submit: {state['invalid']}", evidence
            evidence["errors"] = [l[:120] for l in new if C.ERROR_TEXT.search(l) and len(l) < 200]
            if evidence["errors"] and time.time() > deadline - timeout_s + 4:
                break  # give a late success message a few seconds, then stop

        # Let the lead response land (fake-success UIs render before it does).
        settle_until = time.time() + (1.5 if not net.calls else 3)
        lead = net.lead()
        while (lead is None or not lead.get("body_checked")) and time.time() < settle_until:
            page.wait_for_timeout(300)
            lead = net.lead()
        evidence["lead_request"] = lead

        if ui_hit:
            evidence["success_text"] = ui_hit
            text_id = C.CONFIRMATION_IN_TEXT.search(ui_hit)
            evidence["confirmation_id"] = (lead or {}).get("confirmation_id") or (text_id.group(1) if text_id else None)
            what = f"thank-you page {ui_hit[4:]}" if ui_hit.startswith("url:") else f"receipt text: {ui_hit[:80]}"
            if lead_rejected(lead):
                why = lead.get("body_reject") or f"HTTP {lead['status']}"
                return C.FALSE_POSITIVE, f"{what}, but lead request was rejected ({why})", evidence
            evidence["confidence"] = "high" if lead_accepted(lead) else "medium"
            net_note = f"lead request HTTP {lead['status']}" if lead else "lead request not observed"
            return C.CONFIRMED, f"{what}; {net_note}", evidence

        statuses = [n["status"] for n in net.calls]
        if lead and lead["status"] in (403, 429):
            return C.BLOCKED_WAF, f"lead request returned {lead['status']}", evidence
        if lead_rejected(lead):
            return C.FAILED_SERVER, f"lead request rejected ({lead.get('body_reject') or lead['status']})", evidence
        if not lead and any(s >= 400 for s in statuses):
            return C.FAILED_SERVER, f"POST returned {statuses}", evidence
        if evidence["errors"]:
            return C.FAILED_VALIDATION, f"error text: {evidence['errors'][0]}", evidence
        if lead_accepted(lead) or any(200 <= s < 300 for s in statuses):
            gone = not form_state(frame, form_id)["visible"]
            note = "form disappeared" if gone else "form still shown"
            src = f"lead request HTTP {lead['status']}" if lead else f"POST {statuses}"
            return C.SUBMITTED_UNCONFIRMED, f"{src} accepted, {note}, no receipt message", evidence
        return C.NO_CONFIRMATION, "no receipt text, no URL change, no lead request observed", evidence