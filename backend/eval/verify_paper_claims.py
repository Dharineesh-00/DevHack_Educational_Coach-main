"""
Check each concrete claim of the ICSACS 2026 paper (camera-ready v4) against this repository.

Every claim is listed with the paper section it comes from and an automated
check. Results:

* PASS      the code (or a saved benchmark result) supports the claim
* FAIL      the code or the numbers contradict the claim
* WARN      true with a caveat worth stating in the talk
* PENDING   needs a live-model benchmark result that is not saved yet

Run from backend/:
    python eval/verify_paper_claims.py                      # uses newest full run, else the checkpoint
    python eval/verify_paper_claims.py --results eval/results/<file>.json
    python eval/verify_paper_claims.py --out eval/results/paper_claims.md

No LLM or network is needed; the pipeline checks use a stub model.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import logging
import platform
import re
import sqlite3
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

import orchestrator  # noqa: E402
from db.mock_repo import MockMetricsRepository  # noqa: E402
from db.sql_repo import SQLMetricsRepository  # noqa: E402
from eval.run_benchmark import PAPER_CLAIMS, classification_metrics  # noqa: E402
from problems.definitions import PROBLEMS  # noqa: E402
from problems.misconceptions import TAXONOMY_IDS  # noqa: E402
from services import llm_provider  # noqa: E402

TABLE_IV = ["loop_boundary_error", "indexing_error", "conditional_logic_error", "algorithmic_logic_error",
            "complexity_analysis_error", "initialization_error", "other_unspecified"]
PAPER_SPLIT = {"loop_boundary_error": 8, "indexing_error": 8, "conditional_logic_error": 8,
               "algorithmic_logic_error": 8, "complexity_analysis_error": 6,
               "initialization_error": 6, "other_unspecified": 6}


@dataclass
class Claim:
    section: str
    claim: str
    status: str
    evidence: str


class StubLLM:
    """Returns a fixed category so pipeline wiring can be checked without a model."""

    provider, model = "stub", "stub"

    def __init__(self, label: str) -> None:
        self.label = label
        self.prompts: list[str] = []

    def describe(self) -> str:
        return "stub:stub"

    async def generate(self, prompt, *, system="", options=None, usage_sink=None):
        self.prompts.append(prompt)
        if usage_sink is not None:
            usage_sink.append({"latency_ms": 0.0, "prompt_tokens": 0, "completion_tokens": 0})
        if "Apply in order" in prompt:
            return json.dumps({"id": self.label, "confidence": 1.0, "line": 6})
        return "stub reply"


def _latest_live_result() -> Path | None:
    files = sorted(p for p in (HERE / "results").glob("*.json")
                   if not p.name.startswith(("baseline_", "benchmark_task")) and "offline" not in p.name)
    for p in reversed(files):
        try:
            data = json.loads(p.read_text())
        except ValueError:
            continue
        if {"single", "multi"} <= set(data.get("modes", [])) and data.get("n_submissions", 0) >= 50:
            return p
    return None


def _load_eval(results_path: Path | None, subs: list[dict], n: int):
    """Rows for the first ``n`` submissions of a full run or a --checkpoint file, summarised per mode."""
    from eval.run_benchmark import summarise
    path = results_path or (HERE / "results" / "checkpoint_groq_qwen3.8-27b.json")
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    if "results" in data:
        rows = {m: data["results"][m]["rows"] for m in ("single", "multi") if m in data["results"]}
    else:
        rows = data.get("rows", {})
    want = [s["id"] for s in subs][:n]
    by_mode = {m: {r["id"]: r for r in rows.get(m, [])} for m in ("single", "multi")}
    if not all(i in by_mode["single"] and i in by_mode["multi"] for i in want):
        return None
    ms = summarise([by_mode["single"][i] for i in want])
    mm = summarise([by_mode["multi"][i] for i in want])
    return path.name, data.get("llm_backend", ""), ms, mm


def check_all(results_path: Path | None) -> list[Claim]:
    out: list[Claim] = []
    add = lambda *a: out.append(Claim(*a))  # noqa: E731
    subs = json.loads((HERE / "submissions.json").read_text())
    pkg = json.loads((ROOT / "frontend-new" / "package.json").read_text())
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    reqs = (BACKEND / "requirements.txt").read_text().lower()
    orch_src = inspect.getsource(orchestrator.run)

    # ---- Platform -------------------------------------------------------
    n = len(PROBLEMS)
    add("III-E", "The platform offers 40 programming questions",
        "PASS" if n >= 40 else "FAIL", f"{n} problems defined in problems/definitions.py: {', '.join(PROBLEMS)}")

    want_front = {"react": "19", "vite": "", "tailwindcss": "4", "@monaco-editor/react": "", "axios": "", "lucide-react": ""}
    missing = [k for k, v in want_front.items() if k not in deps or (v and not deps[k].lstrip("^~").startswith(v))]
    add("III-A, Table I", "Frontend: React 19, Vite, Tailwind CSS v4, Monaco, Axios, Lucide React",
        "FAIL" if missing else "PASS", f"missing/other version: {missing}" if missing else
        ", ".join(f"{k} {deps[k]}" for k in want_front))

    back_missing = [k for k in ("fastapi", "uvicorn", "httpx") if k not in reqs]
    add("III-A, Table I", "Backend: FastAPI, Uvicorn, HTTPX", "FAIL" if back_missing else "PASS",
        f"requirements.txt missing {back_missing}" if back_missing else "all in requirements.txt")
    py = platform.python_version()
    add("III-A, Table I", "Backend runs on Python 3.13", "PASS" if py.startswith("3.13") else "WARN",
        f"this check ran on Python {py}; requirements.txt does not pin a Python version")

    import main  # noqa: E402  (FastAPI app)
    routes = {(m, r.path) for r in main.app.routes for m in getattr(r, "methods", set())}
    ok = ("POST", "/submit") in routes and ("POST", "/chat") in routes
    add("III-A", "Two primary endpoints: POST /submit and POST /chat", "PASS" if ok else "FAIL",
        ", ".join(sorted(f"{m} {p}" for m, p in routes if m in ("GET", "POST") and not p.startswith(("/docs", "/openapi", "/redoc")))))

    provs = llm_provider.PROVIDERS
    defaults_ok = (provs["groq"]["default_model"] == "llama-3.1-8b-instant"
                   and "llama-3.3-70b-instruct" in provs["openrouter"]["default_model"])
    add("III-D", "Providers Groq / OpenRouter / Ollama; defaults Llama 3.1 8B Instant, Llama 3.3 70B Instruct, Qwen 2.5 Coder 1.5B",
        "WARN" if defaults_ok else "FAIL",
        "code defaults match the paper, but on 17 Dec 2026 Groq no longer serves llama-3.1-8b-instant "
        "(model_not_found), so the Groq default must be overridden with LLM_MODEL" if defaults_ok else
        f"code defaults: {[(k, v['default_model']) for k, v in provs.items()]}")

    add("III-D, Table I", "Code is executed in the Piston sandbox", "WARN",
        "Piston is used when reachable; if it is down, Python code falls back to an UNSANDBOXED local "
        "subprocess (services/piston_runner.py). Fine for development and this evaluation, not for untrusted users.")

    # ---- Pipeline ---------------------------------------------------------
    gathers = re.findall(r"asyncio\.gather\((.*?)\n\s*\)", orch_src, re.DOTALL)
    critic_parallel = any("critic" in g.lower() and "defender" in g.lower() for g in gathers)
    critic_first = "critic_review = await" in orch_src and any(
        "defender" in g.lower() and "misconception" in g.lower() for g in gathers)
    add("Fig. 1, III-C", "Critic runs first; the Defender and the classifier then run concurrently; the Judge runs last",
        "PASS" if critic_first and not critic_parallel else "FAIL",
        "orchestrator.run: Critic awaited alone, then asyncio.gather(Defender, classifier), then Judge"
        if critic_first and not critic_parallel else f"asyncio.gather groups: {[g[:60] for g in gathers]}")

    add("III-D", "Single-prompt baseline configuration exists", "PASS" if 'mode == "multi"' in orch_src else "FAIL",
        "EVAL_MODE=single / eval_mode='single' runs one prompt for label + feedback")

    llm_provider.set_llm(llm_provider.LLMClient(provider="offline"))
    try:
        r = asyncio.run(orchestrator.run(code=subs[0]["code"], problem_id=subs[0]["problem_id"],
                                         user_id="claims-offline", repo=MockMetricsRepository()))
    finally:
        llm_provider.set_llm(None)
    hint = PROBLEMS["valid_parentheses"].offline_hint
    add("III-D", "Problem-specific Socratic fallback hints when the provider is unavailable",
        "PASS" if hint in r.tutor_feedback else "FAIL", f"offline feedback: \"{r.tutor_feedback[:120]}\"")

    # ---- Misconception detection -----------------------------------------
    add("IV-C, Table IV", "Closed seven-category taxonomy", "PASS" if TAXONOMY_IDS == TABLE_IV else "FAIL",
        ", ".join(TAXONOMY_IDS))
    c_hi = orchestrator.weighted_confidence(1.0, 2, "a = 1\nb = 2\n", r.test_results)
    c_fig = round(0.4 * 1.0 + 0.3 * 1.0 + 0.3 * 0.8, 2)
    ok = c_hi[0] == 1.0 and c_hi[2] == "high" and "0.4 * " in inspect.getsource(orchestrator.weighted_confidence)
    add("IV-C", "Confidence C = 0.4M + 0.3S + 0.3E with bands >=0.80 high, 0.60-0.79 moderate, <0.60 low",
        "PASS" if ok else "FAIL",
        f"orchestrator.weighted_confidence; M = model score, S = 1 if a real faulty line is named, "
        f"E = 1 if a test failed or raised, 0.5 if all passed. Fig. 2 uses E = 0.8 (C = {c_fig}), a value the "
        f"code never produces: either define E in the text or change Fig. 2 to E = 1.0 (C = 1.0).")

    # ---- Trajectory modelling (Fig. 2 scenario) --------------------------
    def first(problem):
        return next(s for s in subs if s["problem_id"] == problem and s["label"] == "indexing_error")
    stub = StubLLM("indexing_error")
    llm_provider.set_llm(stub)
    repo = MockMetricsRepository()
    try:
        rs = [asyncio.run(orchestrator.run(code=s["code"], problem_id=s["problem_id"], user_id="claims-fig2",
                                           repo=repo, eval_mode="multi"))
              for s in (first("evaluate-rpn"), first("min-stack"), first("valid-parentheses"))]
    finally:
        llm_provider.set_llm(None)
    counts = [x.recurrence_count for x in rs]
    streak = [x.same_misconception_streak for x in rs]
    judge3 = [p for p in stub.prompts if "prior occurrences:" in p][-1]
    ok = counts == [0, 1, 2] and streak == [False, False, True] and "Name this pattern explicitly" in judge3
    add("IV-D, Fig. 2", "Two earlier indexing_error events give recurrence count 2, set the streak flag, and the Judge escalates",
        "PASS" if ok else "FAIL", f"recurrence counts {counts}, streak flags {streak}")

    with tempfile.TemporaryDirectory() as tmp:
        sql = SQLMetricsRepository(Path(tmp) / "m.db")
        n1 = asyncio.run(sql.record_misconception("u", "indexing_error", 0.9))
        n2 = asyncio.run(sql.record_misconception("u", "indexing_error", 0.9))
        con = sqlite3.connect(Path(tmp) / "m.db")
        tables = {t for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        con.close()
    ok = "misconception_events" in tables and (n1, n2) == (0, 1)
    add("IV-D", "Misconception events are stored per learner in SQLite (misconception_events)",
        "PASS" if ok else "FAIL", f"tables {sorted(tables)}; prior counts returned {n1}, {n2}")

    judge_sys = orch_src
    ok = "NEVER reveal the solution, write code" in judge_sys and "Never write code or reveal the solution" in judge_sys
    add("IV-E", "Feedback is Socratic and does not reveal the solution", "PASS" if ok else "FAIL",
        "Judge and single-prompt system prompts forbid code and solutions (prompt-level only; "
        "no automatic check that replies contain no code)")

    # ---- Evaluation set ---------------------------------------------------
    from collections import Counter
    split = Counter(s["label"] for s in subs)
    add("VI-G", "50 controlled incorrect submissions: 8 loop, 8 indexing, 8 conditional, 8 algorithmic, 6 complexity, 6 initialization, 6 other",
        "PASS" if len(subs) == 50 and split == PAPER_SPLIT else "FAIL",
        f"{len(subs)} in eval/submissions.json, split {dict(split)}; checked against tests by eval/validate_submissions.py")
    add("VI-G", "Labels are annotator consensus with Po = 0.80, Pe = 0.38, kappa = 0.677",
        "WARN", f"arithmetic is right: (0.80 - 0.38) / (1 - 0.38) = {(0.80 - 0.38) / 0.62:.3f}. "
        "The repo has no second annotator's labels, so the agreement itself cannot be recomputed. "
        "Note: Po = 0.80 on 50 items means the annotators disagreed on 10 submissions.")

    # ---- Further statements in Sections III, VI-A to VI-F ----------------
    app_src = (ROOT / "frontend-new" / "src" / "App.jsx").read_text()
    data_js = ROOT / "frontend-new" / "src" / "data" / "problems.js"
    catalog_src = app_src + (data_js.read_text() if data_js.exists() else "")
    levels = sorted(set(re.findall(r"difficulty:\s*'(\w+)'", catalog_src)))
    add("Table II", "Problems span easy, medium and hard levels",
        "PASS" if {"Easy", "Medium", "Hard"} <= set(levels) else "FAIL",
        f"difficulty levels in the frontend problem list: {levels}")
    n_front = len(re.findall(r"starterCode:", catalog_src))
    n_desc = len(re.findall(r"\n\s+description:", catalog_src))
    add("III-E", "Each question has a problem description and starter code edited in the Monaco Editor",
        "PASS" if n_front and n_front == n_desc and "MonacoEditor" in app_src else "FAIL",
        f"{n_desc} problems with description, {n_front} with starterCode, Monaco editor component used")
    regions = {"left sidebar of problems": "function ProblemSidebar", "problem description and code editor": "function CodeEditorPanel",
               "top-right Socratic chat": "onSendChat", "bottom-right agent terminal": "function AgentTerminal"}
    miss = [k for k, v in regions.items() if v not in app_src]
    add("III-A", "UI has four regions: problem sidebar, description + editor, Socratic chat, agent terminal with Critic/Defender/Judge",
        "FAIL" if miss else "PASS", f"missing: {miss}" if miss else "ProblemSidebar, CodeEditorPanel, IntelligencePanel (chat), AgentTerminal (CRITIC/DEFENDER/JUDGE cards)")

    agent_files = sorted(f.stem for f in (BACKEND / "agents").glob("*.py") if f.stem != "__init__")
    used = [a for a in agent_files if re.search(rf"\bagents\.{a}\b|from agents", (BACKEND / "orchestrator.py").read_text() + (BACKEND / "main.py").read_text())]
    add("III-B", "agents/ package holds code-review, tutoring and complexity agents; db/ stores misconception events",
        "PASS" if used else "WARN",
        f"agents/ has {agent_files}, but the live pipeline does not import them (Critic/Defender/Judge prompts live in "
        f"orchestrator.py). db/ has base_repo, sql_repo, mock_repo." if not used else f"agents used: {used}")

    pos = [orch_src.find(k) for k in ('timings["tests"]', "critic_review = await", "repo.record_misconception", "judge_prompt = (")]
    ok = all(x >= 0 for x in pos) and pos == sorted(pos)
    add("VI-A, Fig. 1", "Fixed order: Submission Evaluation -> Misconception Detection -> Trajectory Modeling -> Judge / Adaptive Feedback",
        "PASS" if ok else "FAIL", "orchestrator.run: tests, Critic, (Defender || classifier), record_misconception "
        "(recurrence count), then Judge" if ok else f"source positions {pos}")

    m = re.search(r"judge_prompt = \((.*?)\n        \)", orch_src, re.DOTALL)
    jp = m.group(1) if m else ""
    needs = {"Critic review": "critic_review", "Defender review": "defender_review",
             "category": "misconception_id", "recurrence count": "recurrence_count"}
    miss = [k for k, v in needs.items() if v not in jp]
    add("III-C", "Judge receives the Critic and Defender outputs, the detected category and the recurrence count",
        "FAIL" if miss else "PASS", f"Judge prompt lacks {miss}" if miss else "all four are in the Judge prompt")

    last = rs[-1]
    ok = last.misconception_confidence is not None and last.misconception_evidence_line
    add("VI-C", "Each tag carries a confidence score and the supporting source line",
        "PASS" if ok else "FAIL", f"Fig. 2 run: confidence {last.misconception_confidence}, band "
        f"{last.confidence_band}, line {last.misconception_evidence_line}")
    ok = "all tests pass but provably suboptimal" in orch_src and "None fit or insufficient evidence → other_unspecified" in orch_src
    add("VI-C", "complexity_analysis_error when output is correct but too slow; other_unspecified when no category has evidence",
        "PASS" if ok else "FAIL", "both rules are in the classifier prompt (orchestrator.py)")
    add("VI-B", "Submission Evaluation reports time and space complexity", "WARN",
        "only as free text: the Critic is asked about time/space complexity when all tests pass; no complexity "
        "field is computed or returned by /submit")

    tr = last.test_results
    ok = tr is not None and (tr.passed, tr.total) == (5, 6)
    fails = [t for t in (tr.results if tr else []) if not t.get("passed", True)] if tr and hasattr(tr, "results") else []
    add("VI-F, Fig. 2(a)", "Fig. 2 submission passes five of six tests and raises IndexError on \"]\"",
        "PASS" if ok else "FAIL", f"valid-parentheses indexing_error submission: {tr.passed}/{tr.total} passed"
        + (f"; failing: {str(fails)[:120]}" if fails else "") if tr else "no test results")

    # ---- Reported numbers (Tables 5 and 6 of camera-ready v4) ---------------
    pcl = PAPER_CLAIMS
    t6 = pcl["table_vi"]
    t6_macro = [sum(v[i] for v in t6.values()) / 7 for i in range(3)]
    f1_ok = all(abs(2 * p_ * r_ / (p_ + r_) - f) < 0.001 for p_, r_, f in t6.values())
    macro_ok = all(abs(a - b) < 0.0001 for a, b in zip(t6_macro, pcl["table_vi_macro"]))
    add("Table 6", "Class-wise F1 = 2PR/(P+R), and the macro row is the mean of the seven classes",
        "PASS" if f1_ok and macro_ok else "FAIL",
        f"macro P/R/F1 recomputed: {t6_macro[0]:.2%} / {t6_macro[1]:.2%} / {t6_macro[2]:.2%}; paper: "
        + " / ".join(f"{x:.2%}" for x in pcl["table_vi_macro"]))
    m5 = pcl["multi"]
    same = (abs(m5["macro_precision"] - pcl["table_vi_macro"][0]) < 1e-4 and abs(m5["macro_recall"] - pcl["table_vi_macro"][1]) < 1e-4
            and abs(m5["macro_f1"] - pcl["table_vi_macro"][2]) < 1e-4)
    add("Table 5 vs Table 6", "Table 5's classification row (multi-agent) and Table 6's macro row are the same run",
        "PASS" if same else "FAIL", f"both give macro P / R / F1 {m5['macro_precision']:.2%} / {m5['macro_recall']:.2%} / {m5['macro_f1']:.2%}")
    add("VI-G vs Tables 5-6", "50 controlled submissions were prepared; the tables report n = 34", "WARN",
        "Table 5's caption states n = 34 and Table 6 gives n per class, so the tables are self-consistent; the "
        "text describes the 50 prepared submissions. If asked, the 34 are S01-S34 of eval/submissions.json.")

    ev = _load_eval(results_path, subs, pcl["n"])
    if ev is None:
        for sec, claim in (("Table 5", "Accuracy, macro F1, latency and tokens match the saved run"),
                           ("Table 6", "Class-wise precision / recall / F1 match the saved run"),
                           ("VI-G", "Per-stage mean times match the saved run")):
            add(sec, claim, "PENDING", "no saved live run with enough rows")
        return out
    name, backend, ms, mm = ev
    model_ok = backend == pcl["model"]
    add("VI-G, Table 5", "All runs used Qwen3.8-27B via Groq for every agent role", "PASS" if model_ok else "FAIL",
        f"{name}: {backend}")
    tol = 0.0001  # paper rounds to 0.01 percentage points
    bad, rows = [], []
    for mode, m in (("single", ms), ("multi", mm)):
        for q, c in pcl[mode].items():
            meas = m[q]
            ok_q = abs(meas - c) <= (tol if q not in ("mean_latency_ms", "mean_tokens_per_submission") else 0.5)
            rows.append(f"{mode} {q} {meas:.4g} (paper {c:g})")
            if not ok_q:
                bad.append(rows[-1])
    add("Table 5", f"Accuracy, macro P/R/F1, latency and tokens on n = {pcl['n']} match the saved run",
        "FAIL" if bad else "PASS", ("mismatch: " + "; ".join(bad)) if bad else "; ".join(rows))
    pc = mm["per_category"]
    bad = [f"{k}: {pc[k]['precision']:.2%}/{pc[k]['recall']:.2%}/{pc[k]['f1']:.2%} vs paper "
           f"{v[0]:.2%}/{v[1]:.2%}/{v[2]:.2%}" for k, v in t6.items()
           if any(abs(pc[k][q] - v[i]) > tol for i, q in enumerate(("precision", "recall", "f1")))]
    sup = {k: pc[k]["support"] for k in t6}
    add("Table 6", "Class-wise precision / recall / F1 (and n per class) match the saved run",
        "FAIL" if bad else "PASS", "; ".join(bad) if bad else f"all seven rows match; n per class {sup}")
    tim = mm.get("agent_timings_ms", {})
    bad = [f"{k} {tim[k]['mean']:.0f} vs {v}" for k, v in pcl["agent_timings_ms"].items()
           if k not in tim or abs(tim[k]["mean"] - v) > 0.5]
    add("VI-G", "Per-stage mean times (tests 33, Critic 987, Defender 1,423, classifier 1,033, Judge 860 ms)",
        "FAIL" if bad else "PASS", "; ".join(bad) if bad else
        "; ".join(f"{k} {v['mean']:,.0f} ms (median {v['median']:,.0f})" for k, v in tim.items()))
    full = _load_eval(results_path, subs, len(subs))
    if full is not None:
        _, _, fs, fm = full
        add("Tables 5-6 vs all 50", f"The n = {pcl['n']} results hold for the full set of {len(subs)} submissions",
            "WARN" if abs(fm["accuracy"] - mm["accuracy"]) > 0.02 or abs(fs["accuracy"] - ms["accuracy"]) > 0.02 else "PASS",
            f"all {len(subs)}: multi {fm['accuracy']:.2%} acc / {fm['macro_f1']:.2%} F1 / {fm['mean_latency_ms']:,.0f} ms / "
            f"{fm['mean_tokens_per_submission']:,.0f} tok; single {fs['accuracy']:.2%} / {fs['macro_f1']:.2%} / "
            f"{fs['mean_latency_ms']:,.0f} ms / {fs['mean_tokens_per_submission']:,.0f} tok "
            f"(paper, n = {pcl['n']}: multi {m5['accuracy']:.2%} / {m5['macro_f1']:.2%}, single "
            f"{pcl['single']['accuracy']:.2%} / {pcl['single']['macro_f1']:.2%})")
    ratio_t = mm["mean_tokens_per_submission"] / ms["mean_tokens_per_submission"]
    ratio_l = mm["mean_latency_ms"] / ms["mean_latency_ms"]
    add("VI-G, VII", "Multi-agent uses about five times the tokens at about 4.8 times the latency",
        "PASS" if 4.5 <= ratio_t <= 5.5 and abs(ratio_l - 4.8) < 0.1 else "FAIL",
        f"tokens x{ratio_t:.2f}, latency x{ratio_l:.2f}")
    return out


def to_markdown(claims: list[Claim], results_path: Path | None) -> str:
    counts = {s: sum(c.status == s for c in claims) for s in ("PASS", "WARN", "FAIL", "PENDING")}
    lines = ["# Paper claims vs repository", "",
             f"Paper: camera-ready v4. Benchmark data: `{results_path.name if results_path else 'eval/results/checkpoint_groq_qwen3.8-27b.json (first 34 submissions)'}`. "
             + ", ".join(f"{k}: {v}" for k, v in counts.items()), "",
             "| # | Section | Claim | Status | Evidence |", "|---|---|---|---|---|"]
    for i, c in enumerate(claims, 1):
        lines.append(f"| {i} | {c.section} | {c.claim} | **{c.status}** | {c.evidence.replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def main_cli() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", help="benchmark JSON to compare with Table V (default: newest full live run)")
    ap.add_argument("--out", help="also write the markdown table here")
    args = ap.parse_args()
    logging.disable(logging.WARNING)
    results_path = Path(args.results) if args.results else _latest_live_result()
    claims = check_all(results_path)
    md = to_markdown(claims, results_path)
    print(md)
    if args.out:
        Path(args.out).write_text(md)
    return 1 if any(c.status == "FAIL" for c in claims) else 0


if __name__ == "__main__":
    sys.exit(main_cli())
