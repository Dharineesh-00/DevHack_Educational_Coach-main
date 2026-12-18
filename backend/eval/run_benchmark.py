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
import os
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
    f1s, precs, recs = [], [], []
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
        if tp + fn:  # macro averages over categories present in the gold labels
            f1s.append(f1)
            precs.append(prec)
            recs.append(rec)
    return {
        "accuracy": acc,
        "macro_precision": sum(precs) / len(precs) if precs else 0.0,
        "macro_recall": sum(recs) / len(recs) if recs else 0.0,
        "macro_f1": sum(f1s) / len(f1s) if f1s else 0.0,
        "per_category": per_cat,
    }


# Values printed in camera-ready v4 (Atlas_ICSACS2026_CameraReady_Template_v4, 18 Dec 2026):
# Tables 5 and 6, "Qwen3.8-27B via Groq, n = 34" (the first 34 submissions, S01-S34).
PAPER_CLAIMS = {
    "n": 34,
    "model": "groq:qwen/qwen3.8-27b",
    "single": {"accuracy": 0.8824, "macro_f1": 0.8823, "mean_latency_ms": 723, "mean_tokens_per_submission": 683},
    "multi": {"accuracy": 0.9412, "macro_precision": 0.9592, "macro_recall": 0.9238, "macro_f1": 0.9317,
              "mean_latency_ms": 3444, "mean_tokens_per_submission": 3458},
    # Stage means quoted in the Evaluation text (ms)
    "agent_timings_ms": {"tests": 33, "critic": 987, "defender": 1423, "classifier": 1033, "judge": 860},
    # Table 6 (multi-agent, class-wise): precision, recall, F1
    "table_vi": {
        "loop_boundary_error": (1.0, 1.0, 1.0),
        "indexing_error": (1.0, 0.80, 0.8889),
        "conditional_logic_error": (1.0, 1.0, 1.0),
        "algorithmic_logic_error": (0.7143, 1.0, 0.8333),
        "complexity_analysis_error": (1.0, 1.0, 1.0),
        "initialization_error": (1.0, 1.0, 1.0),
        "other_unspecified": (1.0, 0.6667, 0.80),
    },
    "table_vi_macro": (0.9592, 0.9238, 0.9317),
}

# Values in the first camera-ready draft (17 Dec 2026), before the live run. Superseded by PAPER_CLAIMS.
PAPER_CLAIMS_V1 = {
    "single": {"accuracy": 0.70, "macro_f1": 0.66, "mean_latency_ms": 3200, "mean_tokens_per_submission": 780},
    "multi": {"accuracy": 0.80, "macro_f1": 0.77, "mean_latency_ms": 8000, "mean_tokens_per_submission": 2040},
    # Table VI (class-wise, labelled "illustrative" in the paper): precision, recall, F1
    "table_vi": {
        "loop_boundary_error": (1.0, 0.875, 0.9333),
        "indexing_error": (0.8889, 1.0, 0.9412),
        "conditional_logic_error": (0.875, 0.875, 0.875),
        "algorithmic_logic_error": (0.875, 0.875, 0.875),
        "complexity_analysis_error": (1.0, 0.8333, 0.9091),
        "initialization_error": (0.75, 1.0, 0.8571),
        "other_unspecified": (1.0, 0.8333, 0.9091),
    },
}


def run_settings() -> dict:
    """Everything needed to reproduce a run (model, prompts' sampling settings, code version)."""
    import platform
    import subprocess

    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE, capture_output=True,
                                text=True, timeout=5).stdout.strip()
    except Exception:
        commit = ""
    llm = llm_provider.get_llm()
    return {
        "provider": llm.provider,
        "model": llm.model,
        "agent_sampling": dict(orchestrator._FAST_OPTS),
        "classifier_sampling": {"max_tokens": 100, "temperature": 0.0},
        "single_prompt_sampling": {"max_tokens": 300, "temperature": 0.0},
        "token_counting": "estimated (chars/4)" if llm.provider == "ollama" else "provider-reported usage",
        "test_runner": os.getenv("PISTON_API_URL", "http://localhost:2000/api/v2/execute") + " (local subprocess fallback if down)",
        "git_commit": commit,
        "python": platform.python_version(),
    }


def critical_path_ms(timings: dict) -> float:
    """End-to-end time without rate-limit waits: tests -> Critic -> max(Defender, classifier) -> Judge.

    Each stage time already excludes its own 429 waits. Defender and classifier run in
    parallel, so their waits overlap and cannot simply be subtracted from the wall time.
    """
    t = timings or {}
    return round(t.get("tests", 0.0) + t.get("single", 0.0) + t.get("critic", 0.0)
                 + max(t.get("defender", 0.0), t.get("classifier", 0.0)) + t.get("judge", 0.0), 1)


EXPECTED_CALLS = {"single": 1, "multi": 4}  # multi: Critic, Defender, classifier, Judge


class QuotaStop(Exception):
    """A provider call failed (usually the daily quota); the checkpoint holds the finished rows."""


async def run_mode(mode: str, subs: list[dict], delay: float,
                   done: list[dict] | None = None, on_row=None) -> dict:
    rows = list(done or [])
    finished = {x["id"] for x in rows}
    for s in subs:
        if s["id"] in finished:
            continue
        repo = MockMetricsRepository()  # fresh history: no cross-submission leakage
        t0 = time.perf_counter()
        r = await orchestrator.run(
            code=s["code"],
            problem_id=s["problem_id"],
            user_id=f"bench-{s['id']}",
            repo=repo,
            eval_mode=mode,
        )
        wall_raw = (time.perf_counter() - t0) * 1000
        # Exclude time spent sleeping on provider 429s (free-tier throttling).
        wall = critical_path_ms(r.agent_timings_ms) if r.agent_timings_ms else wall_raw - r.rate_limit_wait_ms
        rows.append({
            "id": s["id"],
            "problem_id": s["problem_id"],
            "gold": s["label"],
            "pred": r.misconception_id,
            "confidence": r.misconception_confidence,
            "model_confidence": r.misconception_model_confidence,
            "confidence_band": r.confidence_band,
            "evidence_line": r.misconception_evidence_line,
            "correct": r.misconception_id == s["label"],
            "tests": f"{r.test_results.passed}/{r.test_results.total}" if r.test_results else "",
            "latency_ms": round(wall, 1),
            "wall_ms_incl_waits": round(wall_raw, 1),
            "llm_latency_ms_sum": r.llm_latency_ms,
            "rate_limit_wait_ms": r.rate_limit_wait_ms,
            "agent_timings_ms": r.agent_timings_ms or {},
            "llm_calls": r.llm_calls,
            "llm_call_log": r.llm_call_log or [],
            "finished_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens,
            "total_tokens": r.prompt_tokens + r.completion_tokens,
            "feedback": r.tutor_feedback,
            "agent_logs": r.agent_logs,
        })
        print(f"  [{mode}] {s['id']} gold={s['label']:<26} pred={r.misconception_id:<26} "
              f"{wall:7.0f} ms  {rows[-1]['total_tokens']:5d} tok")
        if on_row is not None:
            if r.llm_calls < EXPECTED_CALLS.get(mode, 1):
                rows.pop()  # incomplete: a model call failed, so the label is a fallback, not the model's
                raise QuotaStop(f"{mode} {s['id']}: {r.llm_calls}/{EXPECTED_CALLS.get(mode, 1)} model calls succeeded")
            on_row(mode, rows[-1])
        if delay:
            await asyncio.sleep(delay)
    return {"metrics": summarise(rows), "rows": rows}


def summarise(rows: list[dict]) -> dict:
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
        "agent_timings_ms": agent_timing_summary(rows),
    })
    return metrics


def agent_timing_summary(rows: list[dict]) -> dict:
    """Mean and median wall time per agent/stage across submissions."""
    names: list[str] = []
    for x in rows:
        for k in x.get("agent_timings_ms", {}):
            if k not in names:
                names.append(k)
    out = {}
    for k in names:
        vals = [x["agent_timings_ms"][k] for x in rows if k in x.get("agent_timings_ms", {})]
        out[k] = {"mean": statistics.mean(vals), "median": statistics.median(vals),
                  "min": min(vals), "max": max(vals), "n": len(vals)}
    return out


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
    row("Macro precision", lambda m: f"{m['macro_precision']*100:.1f}%")
    row("Macro recall", lambda m: f"{m['macro_recall']*100:.1f}%")
    row("Macro F1", lambda m: f"{m['macro_f1']*100:.1f}%")
    row("Mean latency / submission", lambda m: f"{m['mean_latency_ms']:.0f} ms")
    row("Median latency / submission", lambda m: f"{m['median_latency_ms']:.0f} ms")
    row("Mean tokens / submission", lambda m: f"{m['mean_tokens_per_submission']:.0f}")
    row("Total tokens", lambda m: f"{m['total_tokens']}")
    row("LLM calls / submission", lambda m: f"{m['llm_calls_per_submission']:.1f}")
    row("Submissions with no LLM reply", lambda m: f"{m['llm_errors']}")
    out += ["", "## Time per agent (ms, rate-limit waits excluded)", "",
            "| Mode | Stage | Mean | Median | Min | Max | n |", "|---|---|---|---|---|---|---|"]
    for mode in report["modes"]:
        for stage, s in report["results"][mode]["metrics"].get("agent_timings_ms", {}).items():
            out.append(f"| {mode} | {stage} | {s['mean']:.0f} | {s['median']:.0f} | {s['min']:.0f} | {s['max']:.0f} | {s['n']} |")
    if "multi" in report["modes"]:
        out += ["", "In multi mode the Critic runs first; the Defender and the classifier then run in parallel, "
                "so the multi-agent latency is about tests + critic + max(defender, classifier) + judge."]
    out += ["", "## Measured vs paper (Table V)", "", "| Measure | Mode | Paper | Measured | Difference |", "|---|---|---|---|---|"]
    for mode in report["modes"]:
        m, c = report["results"][mode]["metrics"], PAPER_CLAIMS.get(mode, {})
        for key, name, pct in (("accuracy", "Accuracy", True), ("macro_f1", "Macro F1", True),
                               ("mean_latency_ms", "Mean latency (ms)", False),
                               ("mean_tokens_per_submission", "Mean tokens", False)):
            if key in c:
                if pct:
                    out.append(f"| {name} | {mode} | {c[key]*100:.0f}% | {m[key]*100:.1f}% | {(m[key]-c[key])*100:+.1f} pts |")
                else:
                    out.append(f"| {name} | {mode} | {c[key]:,} | {m[key]:,.0f} | {m[key]-c[key]:+,.0f} |")
    if "multi" in report["modes"]:
        out += ["", "## Measured vs paper (Table VI, multi-agent)", "",
                "| Category | Paper P / R / F1 | Measured P / R / F1 |", "|---|---|---|"]
        pc = report["results"]["multi"]["metrics"]["per_category"]
        for cat, (p, r, f) in PAPER_CLAIMS["table_vi"].items():
            c = pc[cat]
            out.append(f"| {cat} | {p*100:.1f} / {r*100:.1f} / {f*100:.1f} | "
                       f"{c['precision']*100:.1f} / {c['recall']*100:.1f} / {c['f1']*100:.1f} |")
    out += ["", "## Settings", "", "```json", json.dumps(report.get("settings", {}), indent=2), "```"]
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
    ap.add_argument("--ids", default="", help="comma-separated submission ids to run (default: all)")
    ap.add_argument("--checkpoint", default="",
                    help="resumable run: save each finished row here, skip rows already in it, and stop "
                         "(exit code 3) when a model call fails, e.g. on a free-tier daily quota. Re-run the "
                         "same command later to continue; the report is written once every row is done.")
    args = ap.parse_args()

    subs = json.loads(Path(args.submissions).read_text())
    if args.ids:
        wanted = {i.strip() for i in args.ids.split(",") if i.strip()}
        subs = [s for s in subs if s["id"] in wanted]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    backend = llm_provider.get_llm().describe()
    print(f"LLM backend: {backend}  submissions: {len(subs)}  modes: {modes}")

    results = {}
    if args.checkpoint:
        if args.repeats != 1:
            raise SystemExit("--checkpoint supports --repeats 1 only")
        ck_path = Path(args.checkpoint)
        ck = json.loads(ck_path.read_text()) if ck_path.exists() else {"llm_backend": backend, "rows": {}}
        for saved in ck["rows"].values():  # rows saved before the critical-path fix
            for x in saved:
                if x.get("agent_timings_ms"):
                    x["latency_ms"] = critical_path_ms(x["agent_timings_ms"])
        if ck["llm_backend"] != backend:
            raise SystemExit(f"checkpoint is for {ck['llm_backend']}, current backend is {backend}")

        def save_row(mode: str, row: dict) -> None:
            ck["rows"].setdefault(mode, []).append(row)
            ck_path.write_text(json.dumps(ck, indent=2))

        try:
            for mode in modes:
                results[mode] = await run_mode(mode, subs, args.delay, ck["rows"].get(mode, []), save_row)
        except QuotaStop as exc:
            done = {m: len(ck["rows"].get(m, [])) for m in modes}
            print(f"\nStopped: {exc}. Saved progress {done} of {len(subs)} per mode in {ck_path}. "
                  "Run the same command again later to continue.")
            sys.exit(3)
        order = {s["id"]: i for i, s in enumerate(subs)}
        for mode in modes:
            rows = sorted(results[mode]["rows"], key=lambda x: order[x["id"]])
            results[mode] = {"metrics": summarise(rows), "rows": rows}
    for mode in ([] if args.checkpoint else modes):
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
                "agent_timings_ms": agent_timing_summary(rows),
                "accuracy_per_repeat": [run["metrics"]["accuracy"] for run in runs],
            })
            results[mode] = {"metrics": m, "rows": rows}

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report = {
        "timestamp": stamp, "llm_backend": backend, "n_submissions": len(subs),
        "repeats": args.repeats, "modes": modes, "settings": run_settings(), "results": results,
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
