"""Static configuration: lead data, regex patterns, outcome codes.

Everything the tool "knows" lives here as plain patterns. No LLM calls are
made at runtime; every decision is a deterministic rule that can be read,
tested and tuned.
"""
import re

# Lead details supplied in the assessment brief.
LEAD = {
    "first": "Test",
    "last": "Lead",
    "full": "Test Lead",
    "email": "test@gmail.com",
    "phone": "847-654-3210",
    "phone_digits": "8476543210",
}
# Written into an empty comments box so dealer staff can see it is a test
# (on by default; --no-qa-note leaves optional comment boxes empty).
QA_NOTE = "TEST LEAD - DO NOT CALL - AUTOMATED QA"
# Polling / waiting budgets (seconds). Real dealer pages never go network-idle
# (analytics, chat), so the tool waits for the thing it needs instead.
NAV_SETTLE_MS = 1500      # max network-idle wait after a navigation (pages are polled after)
VEHICLE_WAIT_S = 15       # max wait for vehicle links on an SRP
FORM_WAIT_S = 6           # max wait for a form after clicking a CTA
FIELD_PAUSE_MS = (120, 300)  # random pause between fields (human pacing)
KEY_DELAY_MS = (25, 70)      # random per-keystroke delay for short fields
REQUIRED_COMMENT = QA_NOTE

# ---------------------------------------------------------------- outcomes
CONFIRMED = "CONFIRMED"                      # site showed a receipt message / thank-you page
SUBMITTED_UNCONFIRMED = "SUBMITTED_UNCONFIRMED"  # request accepted (2xx) but no visible receipt
BLOCKED_WAF = "BLOCKED_WAF"                  # 403/429 or bot-wall page
BLOCKED_CAPTCHA = "BLOCKED_CAPTCHA"          # CAPTCHA challenge appeared
FAILED_VALIDATION = "FAILED_VALIDATION"      # form showed field errors
FAILED_SERVER = "FAILED_SERVER"              # lead endpoint returned 4xx/5xx
NO_CONFIRMATION = "NO_CONFIRMATION"          # clicked submit, nothing observable happened
NO_INVENTORY = "NO_INVENTORY"                # could not find a new-inventory page
NO_VEHICLE = "NO_VEHICLE"                    # inventory page had no vehicle links
VEHICLE_NOT_FOUND = "VEHICLE_NOT_FOUND"      # --vehicle given, not found on the SRP or via site search
FORM_NOT_FOUND = "FORM_NOT_FOUND"            # no lead form on the vehicles tried
SUBMIT_FAILED = "SUBMIT_FAILED"              # submit button missing or stayed disabled
ERROR = "ERROR"                              # unexpected exception (see detail)
DRY_RUN = "DRY_RUN"                          # form filled, deliberately not submitted
FALSE_POSITIVE = "FALSE_POSITIVE"            # page said "thank you" but the backend rejected the lead
INTERCEPTED = "INTERCEPTED"                  # --intercept: lead captured + mocked 200, never reached the CRM

# Spec-level status for the per-URL verification report.
STATUS = {
    CONFIRMED: "SUCCESS", FALSE_POSITIVE: "FALSE_POSITIVE",
    BLOCKED_WAF: "BLOCKED", BLOCKED_CAPTCHA: "BLOCKED",
    DRY_RUN: "TEST_MODE", INTERCEPTED: "TEST_MODE",
}  # everything else -> "FAILED"

# Only this outcome counts toward the "5 of 10" target.
SUCCESS_OUTCOMES = {CONFIRMED}

# ---------------------------------------------------------------- navigation
NEW_TEXT = re.compile(
    r"\bnew\b.{0,20}\b(inventory|vehicles?|cars?|trucks?|suvs?|models?)\b|"
    r"^\s*(shop|search|view|browse|all)\s+new\b|^\s*new\s*$",
    re.I,
)
NEW_HREF = re.compile(
    r"new-inventory|new-vehicles|newvehicles|searchnew|search/new|inventory/new|"
    r"new-cars|new-trucks|vehicles/new|condition=new|type=new|/new/?(\?|$|#)|"
    r"new-for-sale|/new-[a-z]+-inventory",
    re.I,
)
NOT_NEW = re.compile(
    r"used|pre-?owned|certified|\bcpo\b|service|parts|special|offer|incentive|"
    r"lease|financ|research|model-?info|showroom|compare|trade|value|review|"
    r"blog|career|about|contact|coupon|rebate|commercial|fleet|accessor|"
    r"schedule|appointment|privacy|sitemap",
    re.I,
)
# Platform-default new-inventory paths. These are platform conventions, not
# per-site hard-coding; they are only tried when link scoring finds nothing.
PLATFORM_NEW_PATHS = {
    "dealer.com": ["/new-inventory/index.htm"],
    "dealerinspire": ["/new-vehicles/"],
    "dealeron": ["/searchnew.aspx"],
    "dealer_eprocess": ["/search/new/"],
    "dealerfire": ["/inventory/new/"],
    "unknown": ["/new-inventory/", "/new-vehicles/", "/searchnew.aspx",
                "/inventory/new/", "/new-inventory/index.htm"],
}

VIN = re.compile(r"(?<![A-Z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Z0-9])", re.I)
VDP_HREF = re.compile(
    r"vehicle-details|vehicledetails|/vdp/|/detail/|/details/|/viewdetails/|"
    r"/inventory/[^/]*\d{4}-|/new/[^/]+/\d{4}-|/new-\d{4}-|/\d{4}-[a-z]+-[a-z0-9-]+",
    re.I,
)
NOT_VDP = re.compile(r"used|pre-?owned|certified|\bcpo\b|/service|/parts|/specials?", re.I)

# Site search box on an SRP / homepage (for --vehicle)
SEARCH_INPUT = r"search|keyword|find (a|your) (vehicle|car)|what are you looking|year, make|make, model"
SEARCH_TOGGLE = r"^\s*search\s*$|open search|search inventory|search icon"
# Best-effort keyword parameters if no search box works (unverified per platform)
SEARCH_PARAMS = ["search", "q", "keyword"]

# ---------------------------------------------------------------- overlays
DISMISS_TEXT = (
    r"^(accept( all)?( cookies)?|i accept|allow all|agree|i agree|got it|ok(ay)?|"
    r"close|no,? thanks|no thank you|not now|maybe later|dismiss|continue|x|×|✕)$"
)
CHAT_WIDGETS = r"gubagoo|carnow|livechat|chat-widget|podium|drift|intercom|activengage|contactatonce"

# ---------------------------------------------------------------- forms
# Calls to action that open a lead form on a VDP, best first.
CTA_PATTERNS = [
    r"check availability|confirm availability|is (it|this) available",
    r"e-?price|get (today'?s |our best |your )?price|unlock (the )?price|(request|get) (a )?quote",  # "Get Quote": DealerOn ePrice modal (beachford.com)
    r"request (more )?info|get more info|more information|ask (a )?question|inquire|contact (us|dealer)|send (a )?message",
    r"schedule (a )?test drive|test drive",
]
CTA_EXCLUDE = re.compile(r"chat|text us|call|directions|trade|financ|credit|calculat|share|print|save", re.I)

SUBMIT_TEXT = r"submit|send|get|request|check|confirm|continue|next|unlock|contact|inquire"

SUCCESS_TEXT = re.compile(
    r"thank(s| you)\b(?!.{0,30}(visiting|choosing|shopping))|"
    r"\breceived\b|we('ll| will) (be in touch|contact|get back|reach out|respond)|"
    r"successfully (sent|submitted)|submission (was )?(successful|received|complete)|"
    r"(request|inquiry|message|information|lead) (has been |was )?(sent|submitted|received)|"
    r"someone will (contact|be in touch|reach out)|a (representative|member of our team|sales)|"
    r"(specialists?|consultants?|associates?|advisors?|our team) will (contact|reach out|be in touch|get back)",
    re.I,
)
SUCCESS_URL = re.compile(r"thank|confirmation|success|submitted", re.I)
ERROR_TEXT = re.compile(
    r"(is |are )?required|invalid|please (enter|provide|correct|fill|select|check)|"
    r"not (a )?valid|went wrong|try again|error occurred|unable to (submit|send|process)",
    re.I,
)
CAPTCHA_TEXT = re.compile(
    r"verify (that )?you('re| are) (a )?human|i'?m not a robot|complete the captcha|"
    r"security check|prove you('re| are) not a robot",
    re.I,
)
CAPTCHA_FRAME = re.compile(r"recaptcha/.*/bframe|hcaptcha\.com/captcha|challenges\.cloudflare\.com", re.I)
WAF_TEXT = re.compile(
    r"access denied|attention required|just a moment|verify you are human|"
    r"request unsuccessful|incapsula|pardon our interruption|you have been blocked|"
    r"forbidden|bot detected|unusual traffic",
    re.I,
)
# Keys in a lead API response that carry a confirmation / lead id.
CONFIRMATION_KEY = re.compile(
    r"^(lead_?id|prospect_?id|confirmation(_?(number|no|id|code))?|reference(_?(number|no|id))?|"
    r"submission_?id|inquiry_?id|ticket_?id|tracking_?id)$", re.I)
CONFIRMATION_IN_TEXT = re.compile(
    r"(?:confirmation|reference|ref|lead|ticket)\s*(?:#|no\.?|number|id)\s*[:#]?\s*([A-Z0-9-]{4,})", re.I)
# Our email as it appears in a request body (raw, URL-encoded, JSON-escaped).
LEAD_MARKERS = ("test@gmail.com", "test%40gmail.com", "test\\u0040gmail.com")

# Network calls that are never the lead POST.
NOISE_HOSTS = re.compile(
    r"google-analytics|googletagmanager|doubleclick|facebook|fbcdn|hotjar|clarity|"
    r"segment|newrelic|nr-data|bing|tiktok|snapchat|pinterest|linkedin|adsrvr|"
    r"criteo|sentry|datadog|optimizely|cookielaw|onetrust|cookiebot|recaptcha|gstatic",
    re.I,
)
