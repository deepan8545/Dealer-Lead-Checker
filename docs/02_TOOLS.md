# 02 · Tools

## Runtime stack (what the tool uses)

| Tool | Role | Why this one |
|---|---|---|
| **Python 3.11+** | Language | Fast to write, rich browser tooling |
| **Playwright** | Drives a real Chromium browser | Dealer sites are JavaScript-rendered; Playwright handles iframes, open shadow DOM, auto-waiting and network capture |
| **Patchright** | Drop-in Playwright replacement with anti-detection patches | Tried first; reduces WAF blocks (Cloudflare/Akamai) that target automation fingerprints. Falls back to Playwright automatically |
| **Google Chrome** (if installed) | Browser channel | A real Chrome build looks less like automation than the bundled Chromium |
| `re`, `json`, `urllib.parse` (stdlib) | All decision logic | Link scoring, VIN detection, field mapping, ZIP extraction and receipt detection are plain rules: testable and free to run |
| **rich** (optional) | Terminal results table | Readable output; the tool falls back to Markdown if it's missing |
| **argparse** (stdlib) | CLI | No extra dependency |

There are **zero LLM or AI SDK calls at runtime.**

## Evidence and observability

| Tool | What it gives |
|---|---|
| Playwright **tracing** (`trace.zip`) | Step-by-step replay with DOM snapshots, screenshots and network calls. Open it with `playwright show-trace trace.zip` |
| Stage screenshots | `01-homepage.png` … `08-after-submit.png` per site |
| `leadcheck doctor` | Fingerprint as bot detectors see it (`navigator.webdriver`, UA vs platform, WebGL, plugins) with risk flags |
| `--intercept` (Playwright `page.route`) | Captures the lead request on a real site and answers with a mocked 200, so the full flow can be tested without reaching the dealer's CRM |
| `result.json` per site | Stages passed/failed with timing, fields filled, honeypots skipped, network POST statuses, receipt text |
| `results.jsonl` + `summary.md/json` per batch | Results table, funnel and outcome counts (see `06_METRICS.md`) |

## Testing

| Tool | Role |
|---|---|
| **pytest** + **pytest-timeout** | Unit tests for every heuristic, plus end-to-end runs; a hung test fails instead of stalling the suite |
| Local mock dealer sites (`tests/mock_sites.py`) | 16 offline sites, each reproducing a real-world blocker. Repeatable and never spams real dealers |

## Build-time tools (used to make the tool, not inside it)

| Tool | How I used it |
|---|---|
| Claude (chat) | Requirements breakdown, domain research, edge-case list, first implementation, mock sites |
| Claude Code in VS Code | Live runs against real dealer sites, debugging failures, iterating on heuristics |
| `playwright codegen` | Recording clicks on a real site to learn its selectors (exploration only; recordings are not shipped) |

## Considered and rejected

| Option | Why not |
|---|---|
| `requests` + BeautifulSoup only | Most dealer SRPs render vehicles with JavaScript, and WAFs block non-browser TLS fingerprints. Fine for parsing saved HTML, not for the live flow |
| LLM-driven browser agents (Browser Use, Stagehand, Skyvern, Playwright MCP at runtime) | The brief asks for a non-agent tool. They're also slower, cost money per run, need API keys and aren't repeatable |
| Recorded per-site scripts (codegen output, no-code recorders) | That's hard-coding each site |
| Selenium + undetected-chromedriver | Works, but Playwright's frame, shadow DOM and network APIs are simpler for this job |
| CAPTCHA-solving services | Out of scope and ethically questionable for a test; blocks are reported honestly instead |
| Serverless hosting (Vercel/Lambda) | Short timeouts and a heavy Chromium binary. Not needed for a CLI |

## Optional extras included

- `Dockerfile`: one-command run with browsers preinstalled.
- `.github/workflows/leadcheck.yml`: runs the test suite on every push; a manual **Run workflow** button takes a URL and uploads screenshots and traces as artifacts. Note: datacenter IPs are blocked more often than home connections, so treat CI live runs as a demo, not the benchmark.
