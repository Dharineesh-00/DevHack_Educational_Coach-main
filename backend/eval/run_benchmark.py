"""
Benchmark the evaluation pipeline for the paper (Section VII-F / Table V).

Runs every labelled incorrect submission in ``eval/submissions.json`` through
both configurations, using the same LLM backend and the same inputs:

* multi  — Critic || Defender (concurrent) -> classifier -> Judge
* single — one prompt that labels and gives feedback

and reports accuracy, macro-F1, a one-vs-rest confusion matrix per category,
end-to-end latency and token consumption.

Usage (from backend/):
    LLM_PROVIDER=groq GROQ_API_KEY=... python eval/run_benchmark.py
    python eval/run_benchmark.py --modes multi --repeats 3

Results are written to eval/results/<timestamp>_<provider>.{json,md}.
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

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE.parent / ".env")

import orchestrator  # noqa: E402
from db.mock_repo import MockMetricsRepository  # noqa: E402
from problems.misconceptions import TAXONOMY_IDS  # noqa: E402
from services import llm_provider  # noqa: E402


def classification_metrics(gold: list[str], pred: list[str]) -> dict:
    n = len(gold)
    acc = sum(g == p for g, p in zip(gold, pred)) / n if n else 0.0
    per_cat = {}
    f1s = []
    for cat in TAXONOMY_IDS:
        tp = sum(g == cat and p == cat for g, p in zip(gold, pred))
        fp = sum(g != cat and p == cat for g, p in zip(gold, pred))
        fn = sum(g == cat and p != cat for g, p in zip(gold, pred))
        tn = n - tp - fp - fn
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per_cat[cat] = {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "accuracy": (tp + tn) / n if n else 0.0,
            "precision": prec, "recall": rec, "f1": f1,
            "support": tp + fn,
        }
        if tp + fn:  # macro-F1 over categories present in the gold labels
            f1s.append(f1)
    return {
        "accuracy": acc,
        "macro_f1": sum(f1s) / len(f1s) if f1s else 0.0,
        "per_category": per_cat,
    }


async def run_mode(mode: str, subs: list[dict], delay: float) -> dict:
    rows = []
    for s in subs:
        repo = MockMetricsRepository()  # fresh history: no cross-submission leakage
        t0 = time.perf_counter()
        r = await orchestrator.run(
            code=s["code"],
            problem_id=s["problem_id"],
            user_id=f"bench-{s['id']}",
            repo=repo,
            eval_mode=mode,
        )
        wall = (time.perf_counter() - t0) * 1000
        rows.append({
            "id": s["id"],
            "problem_id": s["problem_id"],
            "gold": s["label"],
            "pred": r.misconception_id,
            "confidence": r.misconception_confidence,
            "correct": r.misconception_id == s["label"],
            "tests": f"{r.test_results.passed}/{r.test_results.total}" if r.test_results else "",
            "latency_ms": round(wall, 1),
            "llm_latency_ms_sum": r.llm_latency_ms,
            "llm_calls": r.llm_calls,
            "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens,
            "total_tokens": r.prompt_tokens + r.completion_tokens,
            "feedback": r.tutor_feedback,
            "agent_logs": r.agent_logs,
        })
        print(f"  [{mode}] {s['id']} gold={s['label']:<26} pred={r.misconception_id:<26} "
              f"{wall:7.0f} ms  {rows[-1]['total_tokens']:5d} tok")
        if delay:
            await asyncio.sleep(delay)
    metrics = classification_metrics([x["gold"] for x in rows], [x["pred"] for x in rows])
    lat = [x["latency_ms"] for x in rows]
    tok = [x["total_tokens"] for x in rows]
    metrics.update({
        "mean_latency_ms": statistics.mean(lat),
        "median_latency_ms": statistics.median(lat),
        "total_latency_ms": sum(lat),
        "mean_tokens_per_submission": statistics.mean(tok),
        "total_tokens": sum(tok),
        "llm_calls_per_submission": statistics.mean(x["llm_calls"] for x in rows),
        "llm_errors": sum(1 for x in rows if x["llm_calls"] == 0),
    })
    return {"metrics": metrics, "rows": rows}


def to_markdown(report: dict) -> str:
    out = [
        f"# Benchmark results ({report['timestamp']})",
        "",
        f"Backend: `{report['llm_backend']}`. Submissions: {report['n_submissions']}. "
        f"Repeats: {report['repeats']}.",
        "",
        "| Measure | " + " | ".join(report["modes"]) + " |",
        "|---|" + "---|" * len(report["modes"]),
    ]
    def row(name, fn):
        out.append(f"| {name} | " + " | ".join(fn(report["results"][m]["metrics"]) for m in report["modes"]) + " |")
    row("Accuracy", lambda m: f"{m['accuracy']*100:.1f}%")
    row("Macro F1", lambda m: f"{m['macro_f1']*100:.1f}%")
    row("Mean latency / submission", lambda m: f"{m['mean_latency_ms']:.0f} ms")
    row("Median latency / submission", lambda m: f"{m['median_latency_ms']:.0f} ms")
    row("Mean tokens / submission", lambda m: f"{m['mean_tokens_per_submission']:.0f}")
    row("Total tokens", lambda m: f"{m['total_tokens']}")
    row("LLM calls / submission", lambda m: f"{m['llm_calls_per_submission']:.1f}")
    row("Submissions with no LLM reply", lambda m: f"{m['llm_errors']}")
    for mode in report["modes"]:
        out += ["", f"## One-vs-rest per category ({mode})", "",
                "| Category | TP | FP | FN | TN | Acc | Prec | Rec | F1 |", "|---|---|---|---|---|---|---|---|---|"]
        for cat, c in report["results"][mode]["metrics"]["per_category"].items():
            out.append(f"| {cat} | {c['tp']} | {c['fp']} | {c['fn']} | {c['tn']} | "
                       f"{c['accuracy']*100:.0f}% | {c['precision']*100:.0f}% | {c['recall']*100:.0f}% | {c['f1']*100:.1f}% |")
        out += ["", f"### Predictions ({mode})", "", "| ID | Problem | Gold | Predicted | Tests | Latency | Tokens |",
                "|---|---|---|---|---|---|---|"]
        for x in report["results"][mode]["rows"]:
            out.append(f"| {x['id']} | {x['problem_id']} | {x['gold']} | {x['pred']} | {x['tests']} | "
                       f"{x['latency_ms']:.0f} ms | {x['total_tokens']} |")
    return "\n".join(out) + "\n"


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", default="single,multi")
    ap.add_argument("--repeats", type=int, default=1, help="run the set N times per mode")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds between submissions (rate limits)")
    ap.add_argument("--submissions", default=str(HERE / "submissions.json"))
    args = ap.parse_args()

    subs = json.loads(Path(args.submissions).read_text())
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    backend = llm_provider.get_llm().describe()
    print(f"LLM backend: {backend}  submissions: {len(subs)}  modes: {modes}")

    results = {}
    for mode in modes:
        runs = [await run_mode(mode, subs, args.delay) for _ in range(args.repeats)]
        if len(runs) == 1:
            results[mode] = runs[0]
        else:  # flatten repeats: metrics over all predictions
            rows = [r for run in runs for r in run["rows"]]
            m = classification_metrics([x["gold"] for x in rows], [x["pred"] for x in rows])
            lat = [x["latency_ms"] for x in rows]
            tok = [x["total_tokens"] for x in rows]
            m.update({
                "mean_latency_ms": statistics.mean(lat), "median_latency_ms": statistics.median(lat),
                "total_latency_ms": sum(lat), "mean_tokens_per_submission": statistics.mean(tok),
                "total_tokens": sum(tok),
                "llm_calls_per_submission": statistics.mean(x["llm_calls"] for x in rows),
                "llm_errors": sum(1 for x in rows if x["llm_calls"] == 0),
                "accuracy_per_repeat": [run["metrics"]["accuracy"] for run in runs],
            })
            results[mode] = {"metrics": m, "rows": rows}

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report = {
        "timestamp": stamp, "llm_backend": backend, "n_submissions": len(subs),
        "repeats": args.repeats, "modes": modes, "results": results,
    }
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    base = out_dir / f"{stamp}_{backend.split(':')[0]}"
    base.with_suffix(".json").write_text(json.dumps(report, indent=2))
    md = to_markdown(report)
    base.with_suffix(".md").write_text(md)
    print("\n" + md.split("\n## ")[0])
    print(f"Saved {base}.json and {base}.md")


if __name__ == "__main__":
    asyncio.run(main())
