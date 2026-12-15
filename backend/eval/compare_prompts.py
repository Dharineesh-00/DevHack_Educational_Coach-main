"""
Task 5.1 – Compare before and after prompt results.

Reads two baseline JSON files produced by capture_baseline.py and scores
every submission across all eight evaluation metrics:

  1. Accuracy        – misconception_id matches gold label
  2. Relevance       – feedback mentions a token from the submitted code
  3. Consistency     – each agent stays within its assigned role
  4. Hint quality    – hint is Socratic (question present, no code block)
  5. Classification  – per-category precision / recall / F1
  6. Complexity      – complexity keywords present in critic/judge output
  7. Token usage     – prompt + completion token counts
  8. Latency         – wall-clock ms per submission

Usage (from backend/):
    # Capture before (run ONCE before any prompt changes):
    LLM_PROVIDER=offline python eval/capture_baseline.py --tag before

    # Make prompt changes, then capture after:
    LLM_PROVIDER=offline python eval/capture_baseline.py --tag after

    # Compare:
    python eval/compare_prompts.py
    python eval/compare_prompts.py --before eval/results/baseline_before.json \\
                                   --after  eval/results/baseline_after.json

Results are printed to stdout and saved to eval/results/comparison_<stamp>.md
and eval/results/comparison_<stamp>.json.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from problems.misconceptions import TAXONOMY_IDS

# ---------------------------------------------------------------------------
# Metric scorers  (all deterministic — no LLM call required)
# ---------------------------------------------------------------------------

# Tokens that indicate a question is present in the feedback
_QUESTION_RE = re.compile(r"\?")

# Code-block markers that must NOT appear in a Socratic hint
_CODE_BLOCK_RE = re.compile(r"```|def |return |for .* in |while |if .*:|    [a-z]")

# Role-violation patterns per agent
_CRITIC_VIOLATIONS = re.compile(
    r"\bfix\b|\bcorrect code\b|\bhere is\b|\bshould be\b|\btry this\b",
    re.IGNORECASE,
)
_DEFENDER_VIOLATIONS = re.compile(
    r"\bwrong\b|\bbug\b|\berror\b|\bfails\b|\bincorrect\b",
    re.IGNORECASE,
)
_JUDGE_VIOLATIONS = re.compile(
    r"```|def |return |for .* in |while |if .*:",
)

# Complexity keywords expected in critic/judge output when code is suboptimal
_COMPLEXITY_KEYWORDS = re.compile(
    r"\bO\([^)]+\)|\btime complexity\b|\bspace complexity\b|\boptimal\b|\blinear\b|\bquadratic\b",
    re.IGNORECASE,
)

# Code tokens used to check relevance (extracted from submission code)
_IDENTIFIER_RE = re.compile(r"\b([a-zA-Z_][a-zA-Z0-9_]{2,})\b")


def _score_accuracy(row: dict) -> float:
    """1.0 if predicted misconception matches gold label, else 0.0."""
    return 1.0 if row.get("correct") else 0.0


def _score_relevance(row: dict) -> float:
    """
    1.0 if the feedback mentions at least one identifier from the submitted code.
    Checks that the response is grounded in the actual submission.
    """
    code = row.get("code", "")
    feedback = row.get("feedback", "")
    if not code or not feedback:
        return 0.0
    identifiers = set(_IDENTIFIER_RE.findall(code)) - {
        "def", "return", "for", "while", "if", "else", "in", "not",
        "and", "or", "True", "False", "None", "str", "int", "list",
        "bool", "self", "cls",
    }
    return 1.0 if any(tok in feedback for tok in identifiers) else 0.0


def _score_consistency(row: dict) -> float:
    """
    Checks each agent log for role violations.
    Returns the fraction of agents that stayed within their role (0.0–1.0).
    Agents checked: CRITIC, DEFENDER, JUDGE.
    """
    logs: list[str] = row.get("agent_logs", [])
    if not logs:
        return 1.0  # offline fallback — no logs to penalise

    scores = []
    for log in logs:
        if log.startswith("[CRITIC]"):
            text = log[len("[CRITIC]"):].strip()
            scores.append(0.0 if _CRITIC_VIOLATIONS.search(text) else 1.0)
        elif log.startswith("[DEFENDER]"):
            text = log[len("[DEFENDER]"):].strip()
            scores.append(0.0 if _DEFENDER_VIOLATIONS.search(text) else 1.0)
        elif log.startswith("[JUDGE]"):
            text = log[len("[JUDGE]"):].strip()
            scores.append(0.0 if _JUDGE_VIOLATIONS.search(text) else 1.0)

    return statistics.mean(scores) if scores else 1.0


def _score_hint_quality(row: dict) -> float:
    """
    Socratic hint quality (0.0–1.0):
      +0.5  a question mark is present
      +0.5  no code block / raw code in the feedback
    """
    feedback = row.get("feedback", "")
    if not feedback:
        return 0.0
    score = 0.0
    if _QUESTION_RE.search(feedback):
        score += 0.5
    if not _CODE_BLOCK_RE.search(feedback):
        score += 0.5
    return score


def _score_complexity(row: dict) -> float:
    """
    1.0 if any agent log or the feedback contains a complexity keyword.
    Complexity analysis is expected for every submission (even correct ones).
    """
    text = " ".join(row.get("agent_logs", [])) + " " + row.get("feedback", "")
    return 1.0 if _COMPLEXITY_KEYWORDS.search(text) else 0.0


def _score_row(row: dict) -> dict:
    """Compute all per-row metric scores."""
    return {
        "accuracy":    _score_accuracy(row),
        "relevance":   _score_relevance(row),
        "consistency": _score_consistency(row),
        "hint_quality": _score_hint_quality(row),
        "complexity":  _score_complexity(row),
        "tokens":      row.get("total_tokens", 0),
        "latency_ms":  row.get("latency_ms", 0.0),
    }


# ---------------------------------------------------------------------------
# Classification metrics (accuracy / macro-F1 / per-category)
# ---------------------------------------------------------------------------

def _classification_metrics(gold: list[str], pred: list[str]) -> dict:
    n = len(gold)
    acc = sum(g == p for g, p in zip(gold, pred)) / n if n else 0.0
    f1s, per_cat = [], {}
    for cat in TAXONOMY_IDS:
        tp = sum(g == cat and p == cat for g, p in zip(gold, pred))
        fp = sum(g != cat and p == cat for g, p in zip(gold, pred))
        fn = sum(g == cat and p != cat for g, p in zip(gold, pred))
        tn = n - tp - fp - fn
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec  = tp / (tp + fn) if tp + fn else 0.0
        f1   = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per_cat[cat] = {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": prec, "recall": rec, "f1": f1,
            "support": tp + fn,
        }
        if tp + fn:
            f1s.append(f1)
    return {
        "accuracy": acc,
        "macro_f1": sum(f1s) / len(f1s) if f1s else 0.0,
        "per_category": per_cat,
    }


# ---------------------------------------------------------------------------
# Aggregate a list of scored rows into summary statistics
# ---------------------------------------------------------------------------

def _aggregate(rows: list[dict], scored: list[dict]) -> dict:
    def _mean(key: str) -> float:
        vals = [s[key] for s in scored]
        return statistics.mean(vals) if vals else 0.0

    clf = _classification_metrics(
        [r["gold"] for r in rows],
        [r["pred"] for r in rows],
    )
    lat = [s["latency_ms"] for s in scored]
    tok = [s["tokens"] for s in scored]
    return {
        # 1. Accuracy (classification)
        "accuracy":              clf["accuracy"],
        "macro_f1":              clf["macro_f1"],
        "per_category":          clf["per_category"],
        # 2. Relevance
        "relevance":             _mean("relevance"),
        # 3. Consistency
        "consistency":           _mean("consistency"),
        # 4. Hint quality
        "hint_quality":          _mean("hint_quality"),
        # 5. Classification — already in accuracy / macro_f1 / per_category
        # 6. Complexity
        "complexity":            _mean("complexity"),
        # 7. Token usage
        "mean_tokens":           statistics.mean(tok) if tok else 0.0,
        "total_tokens":          sum(tok),
        # 8. Latency
        "mean_latency_ms":       statistics.mean(lat) if lat else 0.0,
        "median_latency_ms":     statistics.median(lat) if lat else 0.0,
    }


# ---------------------------------------------------------------------------
# Load a baseline file and attach code from submissions.json if missing
# ---------------------------------------------------------------------------

def _load(path: Path, subs_path: Path) -> tuple[list[dict], list[dict], dict]:
    """Return (rows, scored_rows, report_dict)."""
    report = json.loads(path.read_text())
    rows: list[dict] = report["rows"]

    # Attach submission code so relevance scoring works
    subs_by_id: dict[str, str] = {}
    if subs_path.exists():
        for s in json.loads(subs_path.read_text()):
            subs_by_id[s["id"]] = s.get("code", "")
    for row in rows:
        if "code" not in row:
            row["code"] = subs_by_id.get(row.get("id", ""), "")

    scored = [_score_row(r) for r in rows]
    return rows, scored, report


# ---------------------------------------------------------------------------
# Delta helpers
# ---------------------------------------------------------------------------

def _delta_str(bv: float, av: float, pct: bool = False, higher_is_better: bool = True) -> str:
    d = av - bv
    sign = "+" if d >= 0 else ""
    arrow = ""
    if d != 0:
        arrow = " ▲" if (d > 0) == higher_is_better else " ▼"
    if pct:
        return f"{bv*100:.1f}% → {av*100:.1f}% ({sign}{d*100:.1f}pp){arrow}"
    return f"{bv:.1f} → {av:.1f} ({sign}{d:.1f}){arrow}"


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------

def _to_markdown(before_report: dict, after_report: dict,
                 bm: dict, am: dict, stamp: str) -> str:
    lines = [
        f"# Prompt comparison report ({stamp})",
        "",
        f"| | Before | After |",
        f"|---|---|---|",
        f"| Tag | `{before_report.get('tag', 'before')}` | `{after_report.get('tag', 'after')}` |",
        f"| Backend | `{before_report.get('backend', '?')}` | `{after_report.get('backend', '?')}` |",
        f"| Mode | `{before_report.get('mode', '?')}` | `{after_report.get('mode', '?')}` |",
        f"| Submissions | {before_report.get('n', '?')} | {after_report.get('n', '?')} |",
        "",
        "## Summary — all 8 evaluation metrics",
        "",
        "| Metric | Before | After | Delta |",
        "|---|---|---|---|",
    ]

    metrics = [
        ("1. Accuracy",       "accuracy",        True,  True),
        ("   Macro F1",       "macro_f1",         True,  True),
        ("2. Relevance",      "relevance",        True,  True),
        ("3. Consistency",    "consistency",      True,  True),
        ("4. Hint quality",   "hint_quality",     True,  True),
        ("6. Complexity",     "complexity",       True,  True),
        ("7. Mean tokens",    "mean_tokens",      False, False),
        ("   Total tokens",   "total_tokens",     False, False),
        ("8. Mean latency",   "mean_latency_ms",  False, False),
        ("   Median latency", "median_latency_ms",False, False),
    ]
    for label, key, pct, hib in metrics:
        bv, av = bm[key], am[key]
        d = av - bv
        sign = "+" if d >= 0 else ""
        arrow = ""
        if d != 0:
            arrow = " ▲" if (d > 0) == hib else " ▼"
        if pct:
            bstr, astr = f"{bv*100:.1f}%", f"{av*100:.1f}%"
            dstr = f"{sign}{d*100:.1f}pp{arrow}"
        else:
            bstr, astr = f"{bv:.1f}", f"{av:.1f}"
            dstr = f"{sign}{d:.1f}{arrow}"
        lines.append(f"| {label} | {bstr} | {astr} | {dstr} |")

    lines += [
        "",
        "## 5. Classification — per-category F1",
        "",
        "| Category | Support | Before F1 | After F1 | Delta |",
        "|---|---|---|---|---|",
    ]
    for cat in TAXONOMY_IDS:
        bc = bm["per_category"].get(cat, {})
        ac = am["per_category"].get(cat, {})
        bf = bc.get("f1", 0.0)
        af = ac.get("f1", 0.0)
        sup = bc.get("support", 0)
        d = af - bf
        sign = "+" if d >= 0 else ""
        arrow = " ▲" if d > 0 else (" ▼" if d < 0 else "")
        lines.append(
            f"| {cat} | {sup} | {bf*100:.1f}% | {af*100:.1f}% | {sign}{d*100:.1f}pp{arrow} |"
        )

    lines += [
        "",
        "## Per-submission detail",
        "",
        "| ID | Problem | Gold | Before pred | After pred | Acc Δ | Hint Δ | Tok Δ | Lat Δ |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    # Build lookup by submission id
    before_by_id = {r["id"]: r for r in before_report["rows"]}
    after_by_id  = {r["id"]: r for r in after_report["rows"]}
    all_ids = list(dict.fromkeys(
        [r["id"] for r in before_report["rows"]] +
        [r["id"] for r in after_report["rows"]]
    ))
    for sid in all_ids:
        br = before_by_id.get(sid, {})
        ar = after_by_id.get(sid, {})
        gold = br.get("gold", ar.get("gold", "?"))
        bp, ap_ = br.get("pred", "?"), ar.get("pred", "?")
        bscore = _score_row({**br, "code": br.get("code", "")})
        ascore = _score_row({**ar, "code": ar.get("code", "")})
        acc_d  = f"{'+' if ascore['accuracy']    >= bscore['accuracy']    else ''}{ascore['accuracy']    - bscore['accuracy']:.0f}"
        hint_d = f"{'+' if ascore['hint_quality'] >= bscore['hint_quality'] else ''}{ascore['hint_quality'] - bscore['hint_quality']:.1f}"
        tok_d  = f"{'+' if ascore['tokens']       >= bscore['tokens']       else ''}{ascore['tokens']       - bscore['tokens']}"
        lat_d  = f"{'+' if ascore['latency_ms']   >= bscore['latency_ms']   else ''}{ascore['latency_ms']   - bscore['latency_ms']:.0f}ms"
        lines.append(
            f"| {sid} | {br.get('problem_id', '?')} | {gold} | {bp} | {ap_} "
            f"| {acc_d} | {hint_d} | {tok_d} | {lat_d} |"
        )

    lines += ["", "---", "_Generated by eval/compare_prompts.py_", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Console summary
# ---------------------------------------------------------------------------

def _print_summary(bm: dict, am: dict, before_tag: str, after_tag: str) -> None:
    W = 32
    print(f"\n{'=' * 70}")
    print(f"  Prompt comparison:  {before_tag!r}  →  {after_tag!r}")
    print(f"{'=' * 70}")
    print(f"  {'Metric':<{W}} {'Before':>10} {'After':>10} {'Delta':>14}")
    print(f"  {'-' * (W + 38)}")

    rows = [
        ("1. Accuracy",        "accuracy",         True,  True),
        ("   Macro F1",        "macro_f1",          True,  True),
        ("2. Relevance",       "relevance",         True,  True),
        ("3. Consistency",     "consistency",       True,  True),
        ("4. Hint quality",    "hint_quality",      True,  True),
        ("6. Complexity",      "complexity",        True,  True),
        ("7. Mean tokens/sub", "mean_tokens",       False, False),
        ("   Total tokens",    "total_tokens",      False, False),
        ("8. Mean latency ms", "mean_latency_ms",   False, False),
        ("   Median latency",  "median_latency_ms", False, False),
    ]
    for label, key, pct, hib in rows:
        bv, av = bm[key], am[key]
        d = av - bv
        sign = "+" if d >= 0 else ""
        arrow = ("▲" if (d > 0) == hib else "▼") if d != 0 else " "
        if pct:
            bstr, astr = f"{bv*100:.1f}%", f"{av*100:.1f}%"
            dstr = f"{sign}{d*100:.1f}pp {arrow}"
        else:
            bstr, astr = f"{bv:.1f}", f"{av:.1f}"
            dstr = f"{sign}{d:.1f} {arrow}"
        print(f"  {label:<{W}} {bstr:>10} {astr:>10} {dstr:>14}")

    print(f"\n  {'5. Classification — per-category F1':}")
    print(f"  {'Category':<32} {'Sup':>4} {'Before':>8} {'After':>8} {'Delta':>10}")
    print(f"  {'-' * 66}")
    for cat in TAXONOMY_IDS:
        bc = bm["per_category"].get(cat, {})
        ac = am["per_category"].get(cat, {})
        bf = bc.get("f1", 0.0)
        af = ac.get("f1", 0.0)
        sup = bc.get("support", 0)
        d = af - bf
        sign = "+" if d >= 0 else ""
        arrow = "▲" if d > 0 else ("▼" if d < 0 else " ")
        print(f"  {cat:<32} {sup:>4} {bf*100:>7.1f}% {af*100:>7.1f}% "
              f"{sign}{d*100:>6.1f}pp {arrow}")
    print(f"{'=' * 70}\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(
        description="Compare before/after baseline JSON files across all 8 evaluation metrics."
    )
    ap.add_argument(
        "--before",
        default=str(HERE / "results" / "baseline_before.json"),
        help="Path to the 'before' baseline JSON (default: eval/results/baseline_before.json)",
    )
    ap.add_argument(
        "--after",
        default=str(HERE / "results" / "baseline_after.json"),
        help="Path to the 'after' baseline JSON (default: eval/results/baseline_after.json)",
    )
    ap.add_argument(
        "--submissions",
        default=str(HERE / "submissions.json"),
        help="Path to submissions.json (used to attach code for relevance scoring)",
    )
    ap.add_argument(
        "--out-dir",
        default=str(HERE / "results"),
        help="Directory to write comparison output files",
    )
    args = ap.parse_args()

    before_path = Path(args.before)
    after_path  = Path(args.after)
    subs_path   = Path(args.submissions)
    out_dir     = Path(args.out_dir)
    out_dir.mkdir(exist_ok=True)

    # Validate inputs
    missing = [p for p in (before_path, after_path) if not p.exists()]
    if missing:
        for p in missing:
            print(f"ERROR: file not found: {p}")
        print("\nRun capture_baseline.py --tag before  (before prompt changes)")
        print("Run capture_baseline.py --tag after   (after prompt changes)")
        sys.exit(1)

    # Load and score
    b_rows, b_scored, b_report = _load(before_path, subs_path)
    a_rows, a_scored, a_report = _load(after_path,  subs_path)

    bm = _aggregate(b_rows, b_scored)
    am = _aggregate(a_rows, a_scored)

    # Console output
    _print_summary(bm, am, b_report.get("tag", "before"), a_report.get("tag", "after"))

    # Save outputs
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    result = {
        "timestamp": stamp,
        "before": {"tag": b_report.get("tag"), "backend": b_report.get("backend"),
                   "mode": b_report.get("mode"), "n": b_report.get("n"),
                   "metrics": bm},
        "after":  {"tag": a_report.get("tag"), "backend": a_report.get("backend"),
                   "mode": a_report.get("mode"), "n": a_report.get("n"),
                   "metrics": am},
        "deltas": {
            k: am[k] - bm[k]
            for k in ("accuracy", "macro_f1", "relevance", "consistency",
                      "hint_quality", "complexity", "mean_tokens",
                      "total_tokens", "mean_latency_ms", "median_latency_ms")
        },
    }

    json_path = out_dir / f"comparison_{stamp}.json"
    md_path   = out_dir / f"comparison_{stamp}.md"
    json_path.write_text(json.dumps(result, indent=2))
    md_path.write_text(_to_markdown(b_report, a_report, bm, am, stamp))

    print(f"Saved {json_path}")
    print(f"Saved {md_path}")


if __name__ == "__main__":
    main()
