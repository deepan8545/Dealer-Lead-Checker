"""Browser launch with anti-detection fallbacks.

Order tried (first that works wins):
  1. Patchright + installed Google Chrome   (best stealth)
  2. Patchright + its bundled Chromium
  3. Playwright + installed Google Chrome
  4. Playwright + bundled Chromium           (most compatible)
"""
import importlib
import os
import sys


from urllib.parse import urlparse


def proxy_settings(url):
    """http://user:pass@host:port -> Playwright proxy dict (credentials split out)."""
    u = urlparse(url)
    out = {"server": f"{u.scheme}://{u.hostname}:{u.port}" if u.port else f"{u.scheme}://{u.hostname}"}
    if u.username:
        out["username"], out["password"] = u.username, u.password or ""
    return out


HEAVY = {"image", "media", "font"}


def _block_heavy_assets(route, request):
    """Skip photos, video and web fonts: dealer pages carry megabytes of them
    and none are needed to find or submit a form. Scripts, XHR and CSS still load."""
    if request.resource_type in HEAVY:
        route.abort()
    else:
        route.continue_()


class BrowserSession:
    def __init__(self, headed: bool = False, engine: str = "auto", proxy: str = None):
        self.headed = headed
        self.proxy = proxy  # e.g. http://user:pass@host:port (residential, US)
        self.engine = engine
        self.pw = None
        self.browser = None
        self.context = None
        self.engine_used = None

    def start(self):
        engines = ["patchright", "playwright"] if self.engine == "auto" else [self.engine]
        errors = []
        for name in engines:
            try:
                mod = importlib.import_module(f"{name}.sync_api")
            except ImportError as e:
                errors.append(f"{name}: not installed ({e})")
                continue
            pw = mod.sync_playwright().start()
            for channel in ("chrome", None):
                try:
                    kwargs = {"headless": not self.headed}
                    if channel:
                        kwargs["channel"] = channel
                    if self.proxy:
                        kwargs["proxy"] = proxy_settings(self.proxy)
                    args = ["--disable-blink-features=AutomationControlled"] if name == "playwright" else []
                    # Extra flags for test harnesses only, e.g. the mock-site suite sets
                    # --disable-features=LocalNetworkAccessChecks so a 127.0.0.1 page may
                    # frame another 127.0.0.1 port (real dealer sites never need this).
                    args += os.environ.get("LEADCHECK_BROWSER_ARGS", "").split()
                    if args:
                        kwargs["args"] = args
                    self.browser = pw.chromium.launch(**kwargs)
                    self.pw = pw
                    self.engine_used = f"{name}/{channel or 'chromium'}"
                    self._new_context()
                    return self
                except Exception as e:  # try the next option
                    errors.append(f"{name}/{channel or 'chromium'}: {str(e).splitlines()[0]}")
            pw.stop()
        raise RuntimeError("No browser could be launched:\n  " + "\n  ".join(errors))

    def _new_context(self):
        self.context = self.new_context()

    def new_context(self, block_assets=False, har_path=None, har_mode=None):
        """A fresh, isolated context (cookies, storage) on the shared browser.
        Batches reuse one browser and open one context per site."""
        version = self.browser.version.split(".")[0]
        # The OS in the UA must match navigator.platform, or fingerprinting
        # scripts see an inconsistency (found with `leadcheck doctor`).
        os_part = {"win32": "Windows NT 10.0; Win64; x64",
                   "darwin": "Macintosh; Intel Mac OS X 10_15_7"}.get(sys.platform, "X11; Linux x86_64")
        ua = (
            f"Mozilla/5.0 ({os_part}) AppleWebKit/537.36 "
            f"(KHTML, like Gecko) Chrome/{version}.0.0.0 Safari/537.36"
        )
        ctx = self.browser.new_context(
            user_agent=ua,
            viewport={"width": 1366, "height": 900},
            locale="en-US",
            timezone_id="America/Chicago",
        )
        ctx.set_default_timeout(15000)
        ctx.set_default_navigation_timeout(45000)
        if block_assets:
            ctx.route("**/*", _block_heavy_assets)
        # HAR record / replay (registered last, so it is consulted first)
        if har_path and har_mode == "record":
            # Every response the page loads is saved into the HAR when the context closes.
            ctx.route_from_har(har_path, update=True, update_content="embed", update_mode="full")
        elif har_path and har_mode == "replay":
            # Serve everything from the HAR; anything not recorded is aborted, so
            # a replay can never reach a live server.
            ctx.route_from_har(har_path, not_found="abort")
        return ctx

    def close(self):
        for closer in (lambda: self.context and self.context.close(),
                       lambda: self.browser and self.browser.close(),
                       lambda: self.pw and self.pw.stop()):
            try:
                closer()
            except Exception:
                pass
