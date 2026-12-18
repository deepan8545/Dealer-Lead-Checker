"""Pure functions that read page HTML: platform fingerprint and dealer ZIP.

Kept free of browser code so they can be unit-tested on saved HTML.
"""
import json
import re
from collections import Counter

# Most specific first: "dealer.com" is a substring risk for the others.
PLATFORM_FINGERPRINTS = [
    ("dealerinspire", r"dealerinspire|dealer-inspire"),
    ("dealeron", r"dealeron"),
    ("dealer_eprocess", r"dealereprocess|eprocess"),
    ("dealerfire", r"dealerfire"),
    ("sincro_cdk", r"cdkglobal|cdk\.com|sincro|cobalt\.com|\bcblt"),
    ("team_velocity", r"teamvelocity|team-velocity"),
    ("jazel", r"jazel"),
    ("fusionzone", r"fusionzone"),
    ("overfuel", r"overfuel"),
    ("dealer.com", r"static\.dealer\.com|pictures\.dealer\.com|\bDDC\.|ddc-"),
]

STATES = (
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO "
    "MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC"
).split()
STATE_ZIP = re.compile(r"\b(?:%s),?\s+(\d{5})(?:-\d{4})?\b" % "|".join(STATES))
JSONLD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)
ITEMPROP_ZIP = re.compile(
    r'itemprop=["\']postalCode["\'][^>]*?(?:content=["\'](\d{5})|>\s*(\d{5}))', re.I
)


def detect_platform(html: str) -> str:
    for name, pattern in PLATFORM_FINGERPRINTS:
        if re.search(pattern, html, re.I):
            return name
    return "unknown"


def _walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def jsonld_objects(html: str):
    for block in JSONLD.findall(html):
        try:
            data = json.loads(block.strip())
        except (json.JSONDecodeError, ValueError):
            continue
        yield from _walk(data)


def extract_zip(html: str):
    """Return (zip, source) or (None, None).

    Priority: JSON-LD postalCode > microdata itemprop > most common
    "ST 12345" pair in the visible text (footer address).
    """
    for obj in jsonld_objects(html):
        pc = obj.get("postalCode")
        if isinstance(pc, (str, int)):
            m = re.match(r"\s*(\d{5})", str(pc))
            if m:
                return m.group(1), "json-ld"
    m = ITEMPROP_ZIP.search(html)
    if m:
        return (m.group(1) or m.group(2)), "microdata"
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    hits = Counter(STATE_ZIP.findall(text))
    if hits:
        return hits.most_common(1)[0][0], "address-text"
    return None, None


def jsonld_vehicle_urls(html: str):
    urls = []
    for obj in jsonld_objects(html):
        t = obj.get("@type")
        types = t if isinstance(t, list) else [t]
        if any(x in ("Car", "Vehicle", "Product", "Offer") for x in types if isinstance(x, str)):
            u = obj.get("url")
            if isinstance(u, str):
                urls.append(u)
    return urls
