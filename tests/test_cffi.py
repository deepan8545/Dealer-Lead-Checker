from curl_cffi import requests

URL = "https://your-site.com"
# Optional: test with a residential proxy if your local/cloud IP is flagged
PROXY = None  # e.g., "http://user:pass@host:port"

with requests.Session(impersonate="chrome", proxy=PROXY, timeout=15) as s:
    # 1. Test homepage load (TLS + HTTP/2 handshake)
    r = s.get(URL, allow_redirects=True)
    print(f"Final URL:   {r.url}")
    print(f"Status Code: {r.status_code}")
    print(f"Server/WAF:  {r.headers.get('server')} | cf-ray: {r.headers.get('cf-ray')}")
    print(f"Cookies Set: {dict(s.cookies)}")

    # 2. Check if your WAF served a challenge page instead of real HTML
    snippet = r.text[:1500].lower()
    blocked = r.status_code in (403, 429) or any(
        w in snippet for w in ("access denied", "just a moment", "pardon our interruption", "incapsula")
    )
    print(f"Blocked/WAF: {blocked}")
