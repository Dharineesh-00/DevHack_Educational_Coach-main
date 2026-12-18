"""
Offline checks for the paper evaluation (no LLM, no network).

* The labelled set matches the split described in the paper.
* A simulated learner who repeats the same mistake triggers the recurrence
  counter and the Judge's escalation (classifier replaced by an oracle that
  returns the gold label, so only the tracking logic is under test).
* The metric code reproduces the paper's Table VI from the confusion counts
  that Table VI implies.
"""

import asyncio
import collections
import json
import re
import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

import orchestrator  # noqa: E402
from db.mock_repo import MockMetricsRepository  # noqa: E402
from eval.run_benchmark import PAPER_CLAIMS_V1, classification_metrics  # noqa: E402
from services import llm_provider  # noqa: E402

SUBS = json.loads((backend_dir / "eval" / "submissions.json").read_text())


def test_labelled_set_matches_paper_split():
    counts = collections.Counter(s["label"] for s in SUBS)
    assert len(SUBS) == 50
    assert counts == {
        "loop_boundary_error": 8, "indexing_error": 8, "conditional_logic_error": 8,
        "algorithmic_logic_error": 8, "complexity_analysis_error": 6,
        "initialization_error": 6, "other_unspecified": 6,
    }
    assert len({s["id"] for s in SUBS}) == 50


class OracleLLM:
    """Stands in for the model: the classifier always answers with ``label``."""

    provider, model = "oracle", "oracle"

    def __init__(self, label: str) -> None:
        self.label = label
        self.prompts: list[str] = []

    def describe(self) -> str:
        return "oracle:test"

    async def generate(self, prompt, *, system="", options=None, usage_sink=None):
        self.prompts.append(prompt)
        if usage_sink is not None:
            usage_sink.append({"latency_ms": 0.0, "prompt_tokens": 0, "completion_tokens": 0})
        if "Apply in order" in prompt:  # the misconception classifier
            return json.dumps({"id": self.label, "confidence": 0.9, "line": 2})
        return "stub reply"


def test_simulated_learner_recurrence_and_escalation():
    # Mirrors Fig. 2 of the paper: indexing errors on Evaluate RPN and Min Stack,
    # then on Valid Parentheses -> recurrence count 2 and the streak flag set.
    def first(problem):
        return next(s for s in SUBS if s["problem_id"] == problem and s["label"] == "indexing_error")
    attempts = [first("evaluate-rpn"), first("min-stack"), first("valid-parentheses")]
    oracle = OracleLLM("indexing_error")
    llm_provider.set_llm(oracle)
    repo = MockMetricsRepository()
    try:
        results = [
            asyncio.run(orchestrator.run(code=s["code"], problem_id=s["problem_id"],
                                         user_id="sim-learner", repo=repo, eval_mode="multi"))
            for s in attempts
        ]
    finally:
        llm_provider.set_llm(None)
    assert [r.misconception_id for r in results] == ["indexing_error"] * 3
    assert [r.recurrence_count for r in results] == [0, 1, 2]
    assert [r.same_misconception_streak for r in results] == [False, False, True]
    judge_prompts = [p for p in oracle.prompts if "prior occurrences:" in p]
    assert len(judge_prompts) == 3
    assert "broad conceptual question" in judge_prompts[0]
    assert "specific operation or condition" in judge_prompts[1]
    assert "Name this pattern explicitly" in judge_prompts[2]
    assert re.search(r"prior occurrences: 2", judge_prompts[2])
    # Every stage is timed.
    for r in results:
        assert set(r.agent_timings_ms) == {"tests", "critic", "defender", "classifier", "judge"}


def test_metrics_reproduce_first_draft_table_vi():
    # Support (gold) per category from the paper: 8,8,8,8,6,6,6.
    support = {"loop_boundary_error": 8, "indexing_error": 8, "conditional_logic_error": 8,
               "algorithmic_logic_error": 8, "complexity_analysis_error": 6,
               "initialization_error": 6, "other_unspecified": 6}
    # TP and predicted-count per category implied by Table VI's precision/recall.
    tp = {"loop_boundary_error": 7, "indexing_error": 8, "conditional_logic_error": 7,
          "algorithmic_logic_error": 7, "complexity_analysis_error": 5,
          "initialization_error": 6, "other_unspecified": 5}
    predicted = {"loop_boundary_error": 7, "indexing_error": 9, "conditional_logic_error": 8,
                 "algorithmic_logic_error": 8, "complexity_analysis_error": 5,
                 "initialization_error": 8, "other_unspecified": 5}
    gold, pred = [], []
    for cat, n in support.items():
        gold += [cat] * tp[cat]
        pred += [cat] * tp[cat]
    # The 5 misclassifications (gold -> predicted) that give those counts.
    errors = [("loop_boundary_error", "conditional_logic_error"),
              ("conditional_logic_error", "algorithmic_logic_error"),
              ("algorithmic_logic_error", "initialization_error"),
              ("complexity_analysis_error", "initialization_error"),
              ("other_unspecified", "indexing_error")]
    for g, p in errors:
        gold.append(g)
        pred.append(p)
    assert collections.Counter(gold) == support and collections.Counter(pred) == predicted
    m = classification_metrics(gold, pred)
    assert round(m["accuracy"], 4) == 0.90
    for cat, (p, r, f) in PAPER_CLAIMS_V1["table_vi"].items():
        c = m["per_category"][cat]
        assert abs(c["precision"] - p) < 1e-3 and abs(c["recall"] - r) < 1e-3 and abs(c["f1"] - f) < 1e-3
    assert abs(m["macro_precision"] - 0.9127) < 1e-3
    assert abs(m["macro_recall"] - 0.8988) < 1e-3
    assert abs(m["macro_f1"] - 0.9000) < 1e-3


def test_weighted_confidence_matches_paper_formula():
    from services.test_runner import ExecutionDetail, TestResults, TestSummary

    code = "def f(s):\n    stack = []\n\n    return stack[-1]\n"
    failed = TestResults(problem_id="p", status="failed", reason="runtime_error", passed=5, total=6, failed=1,
                         summary=TestSummary(passed=5, total=6, failed=1),
                         execution=ExecutionDetail(success=False, stdout="", stderr="", exit_code=1))
    c, line, band = orchestrator.weighted_confidence(1.0, 4, code, failed)
    assert (c, line, band) == (1.0, 4, "high")
    # Blank or out-of-range line -> no source-line evidence, falls back to first code line.
    c, line, band = orchestrator.weighted_confidence(1.0, 3, code, failed)
    assert (c, line, band) == (0.7, 1, "moderate")
    c, _, band = orchestrator.weighted_confidence(0.5, None, code, None)
    assert (c, band) == (0.2, "low")


class QuotaLLM(OracleLLM):
    """Answers ``budget`` calls, then fails like a provider out of daily quota."""

    def __init__(self, label: str, budget: int) -> None:
        super().__init__(label)
        self.budget = budget

    async def generate(self, prompt, *, system="", options=None, usage_sink=None):
        if self.budget <= 0:
            raise llm_provider.LLMUnavailableError("429 daily quota")
        self.budget -= 1
        return await super().generate(prompt, system=system, options=options, usage_sink=usage_sink)


def test_checkpointed_run_stops_on_quota_and_resumes():
    from eval.run_benchmark import QuotaStop, run_mode

    subs = SUBS[:3]
    saved: list[dict] = []
    llm_provider.set_llm(QuotaLLM("indexing_error", budget=6))  # 4 calls per multi row: 1 full row + part of the next
    try:
        try:
            asyncio.run(run_mode("multi", subs, 0, [], lambda m, r: saved.append(r)))
            raise AssertionError("expected QuotaStop")
        except QuotaStop:
            pass
        assert [r["id"] for r in saved] == [subs[0]["id"]]  # the cut-off row is not kept
        llm_provider.set_llm(QuotaLLM("indexing_error", budget=100))
        out = asyncio.run(run_mode("multi", subs, 0, list(saved), lambda m, r: saved.append(r)))
    finally:
        llm_provider.set_llm(None)
    assert [r["id"] for r in out["rows"]] == [s["id"] for s in subs]
    assert all(r["llm_calls"] == 4 for r in out["rows"])


def test_critical_path_latency_counts_parallel_stage_once():
    from eval.run_benchmark import critical_path_ms
    t = {"tests": 30, "critic": 1000, "defender": 1500, "classifier": 900, "judge": 800}
    assert critical_path_ms(t) == 30 + 1000 + 1500 + 800
    assert critical_path_ms({"tests": 30, "single": 700}) == 730
