"""Command-line entry point.

  python -m leadcheck run https://www.somedealer.com [more urls...]
  python -m leadcheck run --sites-file sites.txt
  python -m leadcheck detect https://www.somedealer.com
  python -m leadcheck summary runs/<timestamp>/results.jsonl
"""
import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

from . import navigation as nav
from .browser import BrowserSession
from .report import load_results, markdown, print_table, summarize
from .runner import run_site
from .site_info import detect_platform, extract_zip


def read_sites(args):
    """[(url, vehicle_query_or_None)]. A sites-file line may name a car:
    https://www.dealer.com | 2026 Ford Bronco Sport"""
    sites = [(u, getattr(args, "vehicle", None)) for u in (args.urls or [])]
    if args.sites_file:
        for line in Path(args.sites_file).read_text().splitlines():
            line = line.split("#")[0].strip()
            if line:
                url, _, car = line.partition("|")
                sites.append((url.strip(), car.strip() or getattr(args, "vehicle", None)))
    seen, out = set(), []
    for url, car in sites:  # dedupe, keep order: one submission per site
        if url not in seen:
            seen.add(url)
            out.append((url, car))
    return out


def read_urls(args):
    return [u for u, _ in read_sites(args)]


def cmd_run(args):
    sites = read_sites(args)
    urls = [u for u, _ in sites]
    if not urls:
        sys.exit("Give at least one dealership homepage URL (or --sites-file).")
    out = Path(args.out) / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    if args.start_vdp and len(urls) != 1:
        sys.exit("--start-vdp works with exactly one homepage URL.")
    results = []
    # One browser for the whole batch, one fresh context (cookies, storage) per site.
    session = BrowserSession(headed=args.headed, engine=args.engine, proxy=args.proxy).start()
    try:
        for i, (url, car) in enumerate(sites, 1):
            print(f"\n[{i}/{len(urls)}] {url}" + (f"  (looking for: {car})" if car else ""))
            res = run_site(url, out, headed=args.headed, dry_run=args.dry_run, max_vehicles=args.max_vehicles,
                           engine=args.engine, confirm_timeout=args.timeout, intercept=args.intercept,
                           proxy=args.proxy, qa_note=not args.no_qa_note, message=args.message,
                           session=session, block_assets=not args.no_block_assets, start_vdp=args.start_vdp,
                           vehicle_query=car, har_path=args.replay_har,
                           har_mode="replay" if args.replay_har else None)
            _report_one(res, out)
            results.append(asdict(res))
    finally:
        session.close()
    _finish(results, out)


def _report_one(res, out):
    print(f"  => {res.outcome}: {res.detail}  ({res.seconds}s)")
    print("  " + json.dumps({k: getattr(res, k) for k in (
        "status", "http_status", "confirmation_id", "endpoint_url", "ui_confirmation_text",
        "confidence", "screenshot_path")}))
    with open(out / "results.jsonl", "a") as f:
        f.write(json.dumps(asdict(res)) + "\n")


def _finish(results, out):
    summary = summarize(results)
    (out / "summary.md").write_text(markdown(results, summary))
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print()
    print_table(results, summary)
    print(f"\nArtifacts (screenshots, trace.zip, result.json per site): {out}")


def cmd_detect(args):
    """Read-only: platform, ZIP and inventory-link guess. Never submits."""
    s = BrowserSession(headed=args.headed, engine=args.engine).start()
    try:
        page = s.context.new_page()
        for url in read_urls(args):
            url = url if url.startswith("http") else "https://" + url
            try:
                nav.goto(page, url)
                html = page.content()
                zip_code, src = extract_zip(html)
                links = nav.rank_inventory_links(nav.all_links(page), page.url)
                print(f"{url}\n  platform={detect_platform(html)} zip={zip_code} ({src})\n  new-inventory candidates={links[:3]}")
            except Exception as e:
                print(f"{url}\n  {type(e).__name__}: {str(e).splitlines()[0][:150]}")
    finally:
        s.close()


FINGERPRINT_JS = """() => {
  let gl = {};
  try { const c = document.createElement('canvas').getContext('webgl');
        const d = c.getExtension('WEBGL_debug_renderer_info');
        gl = { vendor: c.getParameter(d.UNMASKED_VENDOR_WEBGL), renderer: c.getParameter(d.UNMASKED_RENDERER_WEBGL) };
  } catch (e) { gl = { error: String(e) }; }
  return { webdriver: navigator.webdriver, userAgent: navigator.userAgent, platform: navigator.platform,
           languages: navigator.languages, plugins: navigator.plugins.length, hardwareConcurrency: navigator.hardwareConcurrency,
           chromeObject: typeof window.chrome !== 'undefined', webgl: gl,
           timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, screen: [screen.width, screen.height] };
}"""

# What a bot detector would flag, and why.
FINGERPRINT_RISKS = [
    (lambda f: f["webdriver"], "navigator.webdriver is true (automation flag)"),
    (lambda f: "Headless" in f["userAgent"], "user agent says HeadlessChrome"),
    (lambda f: f["plugins"] == 0, "zero browser plugins (typical of headless)"),
    (lambda f: not f["chromeObject"], "window.chrome missing"),
    (lambda f: ("Windows" in f["userAgent"]) != f["platform"].startswith("Win")
               or ("Mac" in f["userAgent"]) != f["platform"].startswith("Mac"),
     "user agent OS does not match navigator.platform"),
    (lambda f: "SwiftShader" in str(f["webgl"]) or "llvmpipe" in str(f["webgl"]), "software WebGL renderer (no GPU: headless/VM)"),
]


def cmd_doctor(args):
    """Show what anti-bot scripts can see about this browser, then optionally load a URL."""
    s = BrowserSession(headed=args.headed, engine=args.engine, proxy=args.proxy).start()
    try:
        page = s.context.new_page()
        page.goto("about:blank")
        fp = page.evaluate(FINGERPRINT_JS)
        print(f"engine: {s.engine_used}")
        print(json.dumps(fp, indent=2))
        risks = [msg for check, msg in FINGERPRINT_RISKS if check(fp)]
        print("risk flags:", risks or "none")
        for url in read_urls(args):
            url = url if url.startswith("http") else "https://" + url
            try:
                nav.goto(page, url)
                print(f"{url}: loaded OK, title={page.title()[:60]!r}")
            except nav.BlockedError as e:
                print(f"{url}: BLOCKED ({e})")
            except Exception as e:
                print(f"{url}: {type(e).__name__}: {str(e).splitlines()[0][:120]}")
    finally:
        s.close()


def cmd_record(args):
    """Record a live site's traffic into a HAR, in intercept mode (no lead sent),
    plus a manifest so tests can replay it offline."""
    sites = read_sites(args)
    if len(sites) != 1:
        sys.exit("record takes exactly one homepage URL.")
    url, car = sites[0]
    har = Path(args.har)
    har.parent.mkdir(parents=True, exist_ok=True)
    out = Path(args.out) / time.strftime("%Y%m%d-%H%M%S")
    print(f"Recording {url} -> {har}  (intercept mode: the lead is caught in the browser)")
    res = run_site(url, out, headed=args.headed, engine=args.engine, proxy=args.proxy, intercept=True,
                   confirm_timeout=args.timeout, vehicle_query=car, har_path=str(har), har_mode="record")
    _report_one(res, out)
    manifest = {"homepage": res.input_url, "vehicle": car, "har": har.name,
                "recorded": time.strftime("%Y-%m-%d"), "outcome_when_recorded": res.outcome,
                "payload_ok_when_recorded": res.payload_ok, "vdp_url": res.vdp_url}
    har.with_suffix(".json").write_text(json.dumps(manifest, indent=2))
    print(f"Saved {har} and {har.with_suffix('.json')}. Replay offline with: pytest -m har -v")
    if res.outcome != "INTERCEPTED" or not res.payload_ok:
        print("WARNING: the recording did not reach a captured, valid payload; replays will fail the same way.")


def cmd_canary(args):
    """Read-only drift check: full flow in dry-run (never submits). Exit 1 if any site fails."""
    from .canary import CHECKS, canary_checks
    sites = read_sites(args)
    if not sites:
        sys.exit("Give at least one homepage URL (or --sites-file).")
    out = Path(args.out) / ("canary-" + time.strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True, exist_ok=True)
    report, failed = [], 0
    session = BrowserSession(headed=args.headed, engine=args.engine, proxy=args.proxy).start()
    try:
        for url, car in sites:
            print(f"\n[canary] {url}" + (f"  ({car})" if car else ""))
            res = run_site(url, out, dry_run=True, session=session, vehicle_query=car,
                           headed=args.headed, engine=args.engine, echo=lambda *a: None)
            checks = canary_checks(res)
            failed += not checks["ok"]
            for key, label in CHECKS:
                print(f"  [{'PASS' if checks[key] else 'FAIL'}] {label}")
            print(f"  => {'OK' if checks['ok'] else 'DRIFT: ' + res.outcome + ' - ' + res.detail[:100]}")
            report.append({"site": url, "vehicle": car, "checks": checks, "outcome": res.outcome,
                           "detail": res.detail, "platform": res.platform, "artifacts": res.artifacts})
    finally:
        session.close()
    (out / "canary.json").write_text(json.dumps(report, indent=2))
    print(f"\nCanary: {len(sites) - failed}/{len(sites)} sites OK. Report: {out / 'canary.json'}")
    sys.exit(1 if failed else 0)


def cmd_summary(args):
    results = load_results(args.results)
    summary = summarize(results)
    print(markdown(results, summary))


def main(argv=None):
    p = argparse.ArgumentParser(prog="leadcheck", description="Submit a test inquiry on a dealership site and report receipt.")
    sub = p.add_subparsers(dest="cmd", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("urls", nargs="*", help="dealership homepage URL(s)")
    common.add_argument("--sites-file", help="text file with one URL per line")
    common.add_argument("--headed", action="store_true", help="show the browser window")
    common.add_argument("--engine", default="auto", choices=["auto", "patchright", "playwright"])
    common.add_argument("--proxy", help="proxy URL, e.g. http://user:pass@host:port (US residential)")

    r = sub.add_parser("run", parents=[common], help="full run: find vehicle, submit inquiry, verify")
    r.add_argument("--dry-run", action="store_true", help="fill the form but do NOT submit (development only)")
    r.add_argument("--max-vehicles", type=int, default=3, help="vehicles to try if a VDP has no form")
    r.add_argument("--timeout", type=int, default=15, help="seconds to wait for confirmation after submit")
    r.add_argument("--out", default="runs", help="output folder")
    r.add_argument("--intercept", action="store_true",
                   help="SAFE MODE: capture the lead request and answer it with a mocked 200 (nothing reaches the dealer)")
    r.add_argument("--no-qa-note", action="store_true", help="leave optional comment boxes empty")
    r.add_argument("--message", help="text for comment boxes (default: TEST LEAD - DO NOT CALL - AUTOMATED QA)")
    r.add_argument("--no-block-assets", action="store_true",
                   help="load images/fonts/video too (default skips them for speed)")
    r.add_argument("--start-vdp", help="DEVELOPMENT ONLY: skip inventory discovery and use this vehicle page")
    r.add_argument("--replay-har", help="serve the site from a recorded HAR (offline; nothing reaches the network)")
    r.add_argument("--vehicle", help='find this car on the inventory page / site search, e.g. "2026 Ford Bronco Sport". '
                                     'In a sites file use: URL | car name')
    r.set_defaults(func=cmd_run)

    d = sub.add_parser("detect", parents=[common], help="read-only: platform, ZIP, inventory link")
    d.set_defaults(func=cmd_detect)

    rec = sub.add_parser("record", parents=[common],
                         help="record a live site into a HAR in intercept mode (no lead sent), for offline replay")
    rec.add_argument("--har", required=True, help="output path, e.g. tests/har/lute_riley.har")
    rec.add_argument("--vehicle", help="car to find while recording")
    rec.add_argument("--timeout", type=int, default=15)
    rec.add_argument("--out", default="runs")
    rec.set_defaults(func=cmd_record)

    can = sub.add_parser("canary", parents=[common],
                         help="read-only drift check (dry run, never submits); exit code 1 if any site fails")
    can.add_argument("--vehicle", help="car to look for (or per line in the sites file: URL | car)")
    can.add_argument("--out", default="runs")
    can.set_defaults(func=cmd_canary)

    doc = sub.add_parser("doctor", parents=[common], help="show the browser fingerprint bot detectors see; optionally test URL(s)")
    doc.set_defaults(func=cmd_doctor)

    s = sub.add_parser("summary", help="rebuild the results table from a results.jsonl")
    s.add_argument("results")
    s.set_defaults(func=cmd_summary)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
