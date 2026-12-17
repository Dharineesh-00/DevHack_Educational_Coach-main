"""
Task 4.1 – Baseline capture script.

Run this ONCE before applying any prompt changes to record the baseline,
then run it again after changes to compare.

Usage (from backend/):
    # Before prompt changes:
    LLM_PROVIDER=offline python eval/capture_baseline.py --tag before

    # After prompt changes:
    LLM_PROVIDER=offline python eval/capture_baseline.py --tag after

    # Compare:
    LLM_PROVIDER=offline python eval/capture_baseline.py --compare

Results are written to eval/results/baseline_<tag>.json and baseline_<tag>.md.
The --compare flag prints a side-by-side table of key metrics.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from dotenv import load_dotenv
load_dotenv(HERE.parent / ".env")

import orchestrator
from db.mock_repo import MockMetricsRepository
from problems.misconceptions import TAXONOMY_IDS
from services import llm_provider


def classification_metrics(gold: list[str], pred: list[str]) -> dict:
    n = len(gold)
    acc = sum(g == p for g, p in zip(gold, pred)) / n if n else 0.0
    f1s = []
    per_cat = {}
    for cat in TAXONOMY_IDS:
        tp = sum(g == cat and p == cat for g, p in zip(gold, pred))
        fp = sum(g != cat and p == cat for g, p in zip(gold, pred))
        fn = sum(g == cat and p != cat for g, p in zip(gold, pred))
        tn = n - tp - fp - fn
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec  = tp / (tp + fn) if tp + fn else 0.0
        f1   = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per_cat[cat] = {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
                        "precision": prec, "recall": rec, "f1": f1,
                        "support": tp + fn}
        if tp + fn:
            f1s.append(f1)
    return {
        "accuracy": acc,
        "macro_f1": sum(f1s) / len(f1s) if f1s else 0.0,
        "per_category": per_cat,
    }


async def run_submissions(subs: list[dict], mode: str, delay: float) -> list[dict]:
    rows = []
    for s in subs:
        repo = MockMetricsRepository()
        t0 = time.perf_counter()
        r = await orchestrator.run(
            code=s["code"],
            problem_id=s["problem_id"],
            user_id=f"baseline-{s['id']}",
            repo=repo,
            eval_mode=mode,
        )
        wall_ms = (time.perf_counter() - t0) * 1000
        rows.append({
            "id": s["id"],
            "problem_id": s["problem_id"],
            "gold": s["label"],
            "pred": r.misconception_id,
            "correct": r.misconception_id == s["label"],
            "confidence": r.misconception_confidence,
            "latency_ms": round(wall_ms, 1),
            "llm_calls": r.llm_calls,
            "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens,
            "total_tokens": r.prompt_tokens + r.completion_tokens,
            "feedback": r.tutor_feedback,
        })
        status = "✓" if rows[-1]["correct"] else "✗"
        print(f"  {status} {s['id']:4s}  gold={s['label']:<28} pred={r.misconception_id:<28} "
              f"{wall_ms:6.0f}ms  {rows[-1]['total_tokens']:4d}tok")
        if delay:
            await asyncio.sleep(delay)
    return rows


def build_report(rows: list[dict], mode: str, tag: str, backend: str) -> dict:
    metrics = classification_metrics([r["gold"] for r in rows], [r["pred"] for r in rows])
    lat = [r["latency_ms"] for r in rows]
    tok = [r["total_tokens"] for r in rows]
    metrics.update({
        "mean_latency_ms": statistics.mean(lat),
        "median_latency_ms": statistics.median(lat),
        "mean_tokens": statistics.mean(tok),
        "total_tokens": sum(tok),
        "llm_calls_per_sub": statistics.mean(r["llm_calls"] for r in rows),
    })
    return {
        "tag": tag,
        "mode": mode,
        "backend": backend,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "n": len(rows),
        "metrics": metrics,
        "rows": rows,
    }


def to_markdown(report: dict) -> str:
    m = report["metrics"]
    lines = [
        f"# Baseline: {report['tag']} ({report['mode']} mode)",
        f"Backend: `{report['backend']}` | Submissions: {report['n']} | {report['timestamp']}",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Accuracy | {m['accuracy']*100:.1f}% |",
        f"| Macro F1 | {m['macro_f1']*100:.1f}% |",
        f"| Mean latency | {m['mean_latency_ms']:.0f} ms |",
        f"| Mean tokens/sub | {m['mean_tokens']:.0f} |",
        f"| Total tokens | {m['total_tokens']} |",
        "",
        "| ID | Gold | Predicted | ✓ | Latency | Tokens |",
        "|---|---|---|---|---|---|",
    ]
    for r in report["rows"]:
        ok = "✓" if r["correct"] else "✗"
        lines.append(f"| {r['id']} | {r['gold']} | {r['pred']} | {ok} | "
                     f"{r['latency_ms']:.0f}ms | {r['total_tokens']} |")
    return "\n".join(lines) + "\n"


def compare(before_path: Path, after_path: Path) -> None:
    b = json.loads(before_path.read_text())
    a = json.loads(after_path.read_text())
    bm, am = b["metrics"], a["metrics"]

    def delta(key: str, pct: bool = False) -> str:
        bv, av = bm[key], am[key]
        d = av - bv
        sign = "+" if d >= 0 else ""
        if pct:
            return f"{av*100:.1f}% ({sign}{d*100:.1f}pp)"
        return f"{av:.1f} ({sign}{d:.1f})"

    print("\n=== Baseline comparison ===")
    print(f"{'Metric':<30} {'Before':>12} {'After':>12} {'Delta':>12}")
    print("-" * 66)
    for label, key, pct in [
        ("Accuracy",          "accuracy",         True),
        ("Macro F1",          "macro_f1",          True),
        ("Mean latency (ms)", "mean_latency_ms",   False),
        ("Mean tokens/sub",   "mean_tokens",       False),
        ("Total tokens",      "total_tokens",      False),
    ]:
        bv = bm[key]
        av = am[key]
        d  = av - bv
        sign = "+" if d >= 0 else ""
        if pct:
            bstr = f"{bv*100:.1f}%"
            astr = f"{av*100:.1f}%"
            dstr = f"{sign}{d*100:.1f}pp"
        else:
            bstr = f"{bv:.1f}"
            astr = f"{av:.1f}"
            dstr = f"{sign}{d:.1f}"
        print(f"{label:<30} {bstr:>12} {astr:>12} {dstr:>12}")

    print("\nPer-category F1:")
    print(f"  {'Category':<30} {'Before':>8} {'After':>8} {'Delta':>8}")
    for cat in TAXONOMY_IDS:
        bf = bm["per_category"].get(cat, {}).get("f1", 0.0)
        af = am["per_category"].get(cat, {}).get("f1", 0.0)
        d  = af - bf
        sign = "+" if d >= 0 else ""
        print(f"  {cat:<30} {bf*100:>7.1f}% {af*100:>7.1f}% {sign}{d*100:>6.1f}pp")


async def main() -> None:
    ap = argparse.ArgumentParser(description="Capture or compare baseline benchmark results.")
    ap.add_argument("--tag", default="before",
                    help="Label for this run: 'before' or 'after' (default: before)")
    ap.add_argument("--mode", default="multi", choices=["multi", "single", "both"],
                    help="Evaluation mode: multi, single, or both (default: multi)")
    ap.add_argument("--delay", type=float, default=0.0,
                    help="Seconds between submissions (for rate-limited providers)")
    ap.add_argument("--submissions", default=str(HERE / "submissions.json"))
    ap.add_argument("--compare", action="store_true",
                    help="Compare eval/results/baseline_before.json vs baseline_after.json")
    args = ap.parse_args()

    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)

    if args.compare:
        before = out_dir / "baseline_before.json"
        after  = out_dir / "baseline_after.json"
        if not before.exists() or not after.exists():
            print("ERROR: both baseline_before.json and baseline_after.json must exist.")
            print("Run with --tag before and --tag after first.")
            sys.exit(1)
        compare(before, after)
        return

    subs = json.loads(Path(args.submissions).read_text())
    backend = llm_provider.get_llm().describe()

    modes = ["multi", "single"] if args.mode == "both" else [args.mode]
    for mode in modes:
        mode_tag = f"{args.tag}_{mode}" if args.mode == "both" else args.tag
        print(f"Tag: {mode_tag} | Mode: {mode} | Backend: {backend} | Submissions: {len(subs)}")
        rows = await run_submissions(subs, mode, args.delay)
        report = build_report(rows, mode, mode_tag, backend)

        out_json = out_dir / f"baseline_{mode_tag}.json"
        out_md   = out_dir / f"baseline_{mode_tag}.md"
        out_json.write_text(json.dumps(report, indent=2))
        out_md.write_text(to_markdown(report))

        m = report["metrics"]
        print(f"Accuracy: {m['accuracy']*100:.1f}%  Macro-F1: {m['macro_f1']*100:.1f}%  "
              f"Mean latency: {m['mean_latency_ms']:.0f}ms  Mean tokens: {m['mean_tokens']:.0f}")
        print(f"Saved {out_json} and {out_md}")


if __name__ == "__main__":
    asyncio.run(main())
