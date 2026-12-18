"""Turn per-site results into a table, a funnel and summary metrics."""
import json
from collections import Counter
from pathlib import Path

from . import config as C
from .runner import STAGES

try:
    from rich.console import Console
    from rich.table import Table
except ImportError:  # rich is optional
    Console = Table = None


def load_results(path: Path):
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def furthest(r):
    passed = [s["stage"] for s in r["stages"] if s["ok"]]
    return max((STAGES.index(s) for s in passed if s in STAGES), default=-1)


def summarize(results):
    n = len(results)
    confirmed = sum(r["outcome"] in C.SUCCESS_OUTCOMES for r in results)
    funnel = {stage: sum(furthest(r) >= i for r in results) for i, stage in enumerate(STAGES)}
    return {
        "sites": n,
        "confirmed": confirmed,
        "confirmed_rate": round(confirmed / n, 2) if n else 0,
        "target_met": confirmed >= 5 if n >= 10 else None,
        # --intercept: real confirmation is impossible, so count "would be CONFIRMED"
        "would_confirm": sum(r["outcome"] == C.INTERCEPTED and "would be CONFIRMED" in r["detail"] for r in results),
        "false_positives_caught": sum(r["outcome"] == C.FALSE_POSITIVE for r in results),
        "high_confidence": sum(r.get("confidence") == "high" for r in results),
        "with_confirmation_id": sum(bool(r.get("confirmation_id")) for r in results if r["outcome"] == C.CONFIRMED),
        "outcomes": dict(Counter(r["outcome"] for r in results).most_common()),
        "platforms": dict(Counter(r["platform"] for r in results).most_common()),
        "funnel": funnel,
        "avg_seconds": round(sum(r["seconds"] for r in results) / n, 1) if n else 0,
    }


def markdown(results, summary):
    lines = ["| # | Site | Platform | Outcome | Confidence | Lead HTTP | Furthest stage | Detail | Secs |",
             "|---|------|----------|---------|------------|-----------|----------------|--------|------|"]
    for i, r in enumerate(results, 1):
        stage = STAGES[furthest(r)] if furthest(r) >= 0 else "-"
        lines.append(f"| {i} | {r['input_url']} | {r['platform']} | **{r['outcome']}** | {r.get('confidence') or '-'} | "
                     f"{r.get('http_status') or '-'} | {stage} | "
                     f"{r['detail'][:90].replace('|', '/')} | {r['seconds']} |")
    lines += ["", f"**Confirmed: {summary['confirmed']} / {summary['sites']}** "
                  f"(rate {summary['confirmed_rate']:.0%}, avg {summary['avg_seconds']}s per site). "
                  f"High confidence: {summary['high_confidence']}. "
                  f"False positives caught: {summary['false_positives_caught']}.", "",
              "Funnel (sites that got at least this far):", ""]
    lines += [f"- {stage}: {count}" for stage, count in summary["funnel"].items()]
    lines += ["", "Outcomes: " + ", ".join(f"{k}={v}" for k, v in summary["outcomes"].items())]
    return "\n".join(lines)


def print_table(results, summary):
    if Console is None:
        print(markdown(results, summary))
        return
    con = Console()
    t = Table(title="Dealer lead submission results")
    for col in ("#", "Site", "Platform", "Outcome", "Detail", "Secs"):
        t.add_column(col, overflow="fold")
    for i, r in enumerate(results, 1):
        color = "green" if r["outcome"] == C.CONFIRMED else ("yellow" if "BLOCKED" in r["outcome"] else "red")
        t.add_row(str(i), r["input_url"], r["platform"], f"[{color}]{r['outcome']}[/]", r["detail"][:80], str(r["seconds"]))
    con.print(t)
    if any(r["outcome"] == C.INTERCEPTED for r in results):
        con.print(f"[bold]Intercept mode: would be CONFIRMED {summary['would_confirm']}/{summary['sites']}[/] "
                  "(no lead was sent, so nothing is counted as confirmed)")
    con.print(f"[bold]Confirmed {summary['confirmed']}/{summary['sites']}[/]  funnel: "
              + "  ".join(f"{k}={v}" for k, v in summary["funnel"].items()))