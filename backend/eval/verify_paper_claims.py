"""
Check each concrete claim of the ICSACS 2026 paper against this repository.

Every claim is listed with the paper section it comes from and an automated
check. Results:

* PASS      the code (or a saved benchmark result) supports the claim
* FAIL      the code or the numbers contradict the claim
* WARN      true with a caveat worth stating in the talk
* PENDING   needs a live-model benchmark result that is not saved yet

Run from backend/:
    python eval/verify_paper_claims.py                      # uses newest live result in eval/results/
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
    add("Fig. 1, III-C", "Critic and Defender run in parallel", "PASS" if critic_parallel else "FAIL",
        "Critic and Defender share one asyncio.gather" if critic_parallel else
        "since PR #2 the Critic runs first and its review feeds the Defender and classifier, which then run "
        "in parallel (Critic -> Defender || classifier -> Judge). Update Fig. 1 and the text, or the code.")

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

    # ---- Reported numbers -------------------------------------------------
    t6 = PAPER_CLAIMS["table_vi"]
    tp = {"loop_boundary_error": 7, "indexing_error": 8, "conditional_logic_error": 7, "algorithmic_logic_error": 7,
          "complexity_analysis_error": 5, "initialization_error": 6, "other_unspecified": 5}
    implied_acc = sum(tp.values()) / 50
    add("Table V vs Table VI", "Classification accuracy 90.00% (Table V row 1, Table VI) and multi-agent accuracy 80% (Table V row 2)",
        "FAIL", f"Table VI's precision/recall imply {sum(tp.values())}/50 correct = {implied_acc:.0%} (macro F1 "
        f"{sum(v[2] for v in t6.values()) / 7:.2%}), which cannot also be the 80% / 77% multi-agent result. "
        "State which configuration and model Table VI is for, or make the two rows agree.")

    t6_macro = [sum(v[i] for v in t6.values()) / 7 for i in range(3)]
    f1_ok = all(abs(2 * p_ * r_ / (p_ + r_) - f) < 0.001 for p_, r_, f in t6.values())
    ok = f1_ok and [round(x, 4) for x in t6_macro] == [0.9127, 0.8988, 0.9]
    add("Table VI", "Class-wise F1 = 2PR/(P+R) and the macro row 91.27% / 89.88% / 90.00% is the mean of the classes",
        "PASS" if ok else "FAIL", f"macro P/R/F1 recomputed: {t6_macro[0]:.2%} / {t6_macro[1]:.2%} / {t6_macro[2]:.2%}")

    if results_path is None:
        add("Table VI", "Class-wise precision / recall / F1 match a live run", "PENDING",
            "no full live benchmark result saved yet")
        add("VI-G", "Run time of each agent (Critic, Defender, classifier, Judge)", "PENDING",
            "recorded per submission by eval/run_benchmark.py once a live run is saved")
    if results_path is None:
        add("Table V", "Single-prompt 70% acc / 66% F1, multi-agent 80% / 77%, 3,200 ms / 8,000 ms, 780 / 2,040 tokens",
            "PENDING", "no full live benchmark result saved yet; run eval/run_benchmark.py with a live model")
    else:
        rep = json.loads(results_path.read_text())
        rows = []
        for mode in ("single", "multi"):
            m, c = rep["results"][mode]["metrics"], PAPER_CLAIMS[mode]
            rows.append(f"{mode}: acc {m['accuracy']:.0%} (paper {c['accuracy']:.0%}), F1 {m['macro_f1']:.0%} "
                        f"(paper {c['macro_f1']:.0%}), {m['mean_latency_ms']:,.0f} ms (paper {c['mean_latency_ms']:,}), "
                        f"{m['mean_tokens_per_submission']:,.0f} tok (paper {c['mean_tokens_per_submission']:,})")
        ms, mm = rep["results"]["single"]["metrics"], rep["results"]["multi"]["metrics"]
        within = all(abs(rep["results"][k]["metrics"][q] - PAPER_CLAIMS[k][q]) <= 0.05
                     for k in ("single", "multi") for q in ("accuracy", "macro_f1"))
        direction = mm["accuracy"] > ms["accuracy"] and mm["macro_f1"] > ms["macro_f1"]
        add("Table V", "Multi-agent beats single-prompt on accuracy and macro F1",
            "PASS" if direction else "FAIL", f"{results_path.name} ({rep['llm_backend']}): " + "; ".join(rows))
        add("Table V", "Measured accuracy / F1 within 5 points of the paper's values",
            "PASS" if within else "FAIL", "see the row above; model: " + rep["llm_backend"])
        pc = mm["per_category"]
        diffs = [f"{k}: F1 {pc[k]['f1']:.0%} (paper {v[2]:.0%})" for k, v in t6.items() if k in pc]
        close = all(abs(pc[k]["f1"] - v[2]) <= 0.10 for k, v in t6.items() if k in pc)
        add("Table VI", "Class-wise F1 of the multi-agent run within 10 points of Table VI",
            "PASS" if close else "FAIL", "; ".join(diffs))
        tim = mm.get("agent_timings_ms", {})
        add("VI-G", "Run time of each agent (Critic, Defender, classifier, Judge)", "PASS" if tim else "FAIL",
            "; ".join(f"{k} mean {v['mean']:,.0f} ms (median {v['median']:,.0f})" for k, v in tim.items())
            or "no agent timings in the result")
    return out


def to_markdown(claims: list[Claim], results_path: Path | None) -> str:
    counts = {s: sum(c.status == s for c in claims) for s in ("PASS", "WARN", "FAIL", "PENDING")}
    lines = ["# Paper claims vs repository", "",
             f"Benchmark result used: `{results_path.name if results_path else 'none'}`. "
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
