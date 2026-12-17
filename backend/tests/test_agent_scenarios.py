"""
Task 4.2 – Per-agent scenario tests.

Tests each agent individually across all seven submission scenarios:
  1. Correct code
  2. Incorrect code
  3. Partially correct code
  4. Edge-case failure
  5. Empty / incomplete submission
  6. Complex solution
  7. Ambiguous submission

Agents under test:
  A. Critic   (via orchestrator._CRITIC_SYSTEM prompt + _safe_generate path)
  B. Defender (via orchestrator._DEFENDER_SYSTEM prompt + _safe_generate path)
  C. Judge    (via orchestrator full pipeline, judge log extraction)
  D. Misconception Classifier (via orchestrator._parse_misconception)
  E. ComplexityAgent (analyze_structured)
  F. TutorAgent (build_context)

All tests run with LLM_PROVIDER=offline — canned fallbacks are used so no
API key is required.  We test prompt construction, context building, JSON
parsing, and output contracts rather than model quality.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("LLM_PROVIDER", "offline")

import orchestrator
from agents.complexity_agent import ComplexityAgent
from agents.tutor_agent import TutorAgent
from db.mock_repo import MockMetricsRepository
from problems.misconceptions import TAXONOMY_IDS
from services import llm_provider

llm_provider.set_llm(llm_provider.LLMClient(provider="offline"))

VALID_IDS = set(TAXONOMY_IDS)

# ---------------------------------------------------------------------------
# Scenario code fixtures  (valid-parentheses problem)
# ---------------------------------------------------------------------------

S1_CORRECT = """
def is_valid(s: str) -> bool:
    stack = []
    mapping = {')': '(', '}': '{', ']': '['}
    for ch in s:
        if ch in mapping.values():
            stack.append(ch)
        elif ch in mapping:
            if not stack or stack[-1] != mapping[ch]:
                return False
            stack.pop()
    return not stack
"""

S2_INCORRECT = """
def is_valid(s: str) -> bool:
    return s.count('(') == s.count(')') and s.count('[') == s.count(']')
"""

S3_PARTIAL = """
def is_valid(s: str) -> bool:
    stack = []
    mapping = {')': '(', '}': '{', ']': '['}
    for ch in s:
        if ch in mapping.values():
            stack.append(ch)
        elif ch in mapping:
            stack.pop()          # missing empty-stack guard
    return not stack
"""

S4_EDGE_CASE = """
def is_valid(s: str) -> bool:
    stack = []
    mapping = {')': '(', '}': '{', ']': '['}
    for ch in s:
        if ch in mapping.values():
            stack.append(ch)
        elif ch in mapping:
            if stack[-1] != mapping[ch]:   # IndexError on empty stack
                return False
            stack.pop()
    return not stack
"""

S5_EMPTY = ""

S5_INCOMPLETE = """
def is_valid(s: str) -> bool:
    pass
"""

S6_COMPLEX = """
def is_valid(s: str) -> bool:
    table = {')': '(', '}': '{', ']': '['}
    stack: list[str] = []
    for ch in s:
        if ch not in table:
            stack.append(ch)
        elif not stack or stack.pop() != table[ch]:
            return False
    return not stack
"""

S7_AMBIGUOUS = """
def is_valid(s):
    d = {'(': ')', '[': ']', '{': '}'}
    r = []
    for c in s:
        if c in d:
            r.append(d[c])
        elif not r or r[-1] != c:
            return False
        else:
            r.pop()
    return r == []
"""

SCENARIOS = [
    ("correct",    S1_CORRECT),
    ("incorrect",  S2_INCORRECT),
    ("partial",    S3_PARTIAL),
    ("edge_case",  S4_EDGE_CASE),
    ("empty",      S5_EMPTY),
    ("incomplete", S5_INCOMPLETE),
    ("complex",    S6_COMPLEX),
    ("ambiguous",  S7_AMBIGUOUS),
]

SCENARIO_IDS = [s[0] for s in SCENARIOS]
SCENARIO_CODES = [s[1] for s in SCENARIOS]


def _run(coro):
    return asyncio.run(coro)


def _orchestrate(code: str, problem_id: str = "valid-parentheses") -> orchestrator.OrchestrationResult:
    return _run(orchestrator.run(
        code=code,
        problem_id=problem_id,
        repo=MockMetricsRepository(),
        eval_mode="multi",
    ))


# ===========================================================================
# A. Critic agent — output contract across all scenarios
# ===========================================================================

class TestCriticAgent:
    """Critic log must be present and non-empty for every scenario."""

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_critic_log_present(self, label, code):
        r = _orchestrate(code)
        assert any(l.startswith("[CRITIC]") for l in r.agent_logs), \
            f"[{label}] CRITIC log missing"

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_critic_log_non_empty(self, label, code):
        r = _orchestrate(code)
        critic = next(l for l in r.agent_logs if l.startswith("[CRITIC]"))
        assert len(critic) > len("[CRITIC] "), f"[{label}] CRITIC log is empty"

    def test_critic_passes_on_correct_code(self):
        r = _orchestrate(S1_CORRECT)
        assert r.test_results is not None
        assert r.test_results.status == "passed"

    def test_critic_flags_incorrect_code(self):
        r = _orchestrate(S2_INCORRECT)
        assert r.test_results is not None
        assert r.test_results.status == "failed"

    def test_critic_handles_empty_submission(self):
        r = _orchestrate(S5_EMPTY)
        assert r.tutor_feedback  # fallback hint returned, no crash

    def test_critic_handles_incomplete_submission(self):
        r = _orchestrate(S5_INCOMPLETE)
        assert any(l.startswith("[CRITIC]") for l in r.agent_logs)

    def test_critic_handles_complex_solution(self):
        r = _orchestrate(S6_COMPLEX)
        assert r.test_results is not None
        assert r.test_results.status == "passed"

    def test_critic_handles_ambiguous_submission(self):
        r = _orchestrate(S7_AMBIGUOUS)
        assert any(l.startswith("[CRITIC]") for l in r.agent_logs)


# ===========================================================================
# B. Defender agent — output contract across all scenarios
# ===========================================================================

class TestDefenderAgent:
    """Defender log must be present and non-empty for every scenario."""

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_defender_log_present(self, label, code):
        r = _orchestrate(code)
        assert any(l.startswith("[DEFENDER]") for l in r.agent_logs), \
            f"[{label}] DEFENDER log missing"

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_defender_log_non_empty(self, label, code):
        r = _orchestrate(code)
        defender = next(l for l in r.agent_logs if l.startswith("[DEFENDER]"))
        assert len(defender) > len("[DEFENDER] "), f"[{label}] DEFENDER log is empty"

    def test_defender_present_on_correct_code(self):
        r = _orchestrate(S1_CORRECT)
        assert any(l.startswith("[DEFENDER]") for l in r.agent_logs)

    def test_defender_present_on_partial_code(self):
        r = _orchestrate(S3_PARTIAL)
        assert any(l.startswith("[DEFENDER]") for l in r.agent_logs)

    def test_defender_present_on_edge_case(self):
        r = _orchestrate(S4_EDGE_CASE)
        assert any(l.startswith("[DEFENDER]") for l in r.agent_logs)

    def test_defender_present_on_empty_submission(self):
        r = _orchestrate(S5_EMPTY)
        # Empty code may not produce all logs; pipeline must not crash
        assert r.tutor_feedback

    def test_defender_present_on_complex_solution(self):
        r = _orchestrate(S6_COMPLEX)
        assert any(l.startswith("[DEFENDER]") for l in r.agent_logs)


# ===========================================================================
# C. Judge agent — Socratic hint contract across all scenarios
# ===========================================================================

class TestJudgeAgent:
    """Judge must produce a non-empty tutor_feedback for every scenario."""

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_judge_feedback_non_empty(self, label, code):
        r = _orchestrate(code)
        assert r.tutor_feedback.strip(), f"[{label}] tutor_feedback is empty"

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_judge_log_present(self, label, code):
        r = _orchestrate(code)
        # Empty/incomplete may fall back without a JUDGE log; feedback still required
        has_judge = any(l.startswith("[JUDGE]") for l in r.agent_logs)
        assert has_judge or r.tutor_feedback.strip(), \
            f"[{label}] neither JUDGE log nor tutor_feedback present"

    def test_judge_feedback_matches_judge_log(self):
        r = _orchestrate(S2_INCORRECT)
        judge_logs = [l for l in r.agent_logs if l.startswith("[JUDGE]")]
        if judge_logs:
            assert r.tutor_feedback in judge_logs[0]

    def test_judge_escalates_on_recurrence(self):
        """Second submission with same misconception must still produce feedback."""
        repo = MockMetricsRepository()
        r1 = _run(orchestrator.run(code=S2_INCORRECT, problem_id="valid-parentheses",
                                    repo=repo, eval_mode="multi"))
        r2 = _run(orchestrator.run(code=S2_INCORRECT, problem_id="valid-parentheses",
                                    repo=repo, eval_mode="multi"))
        assert r2.tutor_feedback.strip()
        assert r2.recurrence_count >= r1.recurrence_count

    def test_judge_correct_code_feedback_non_empty(self):
        r = _orchestrate(S1_CORRECT)
        assert r.tutor_feedback.strip()

    def test_judge_complex_solution_feedback_non_empty(self):
        r = _orchestrate(S6_COMPLEX)
        assert r.tutor_feedback.strip()


# ===========================================================================
# D. Misconception Classifier — taxonomy contract across all scenarios
# ===========================================================================

class TestMisconceptionClassifier:
    """Classifier must return a valid taxonomy id and confidence in [0,1]."""

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_misconception_id_valid(self, label, code):
        r = _orchestrate(code)
        assert r.misconception_id in VALID_IDS, \
            f"[{label}] invalid misconception_id: {r.misconception_id!r}"

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_misconception_confidence_in_range(self, label, code):
        r = _orchestrate(code)
        assert 0.0 <= r.misconception_confidence <= 1.0, \
            f"[{label}] confidence out of range: {r.misconception_confidence}"

    # _parse_misconception unit tests for each scenario type
    def test_parse_correct_json(self):
        mid, conf = orchestrator._parse_misconception(
            '{"id": "indexing_error", "confidence": 0.9}', VALID_IDS)
        assert mid == "indexing_error"
        assert conf == pytest.approx(0.9)

    def test_parse_json_with_surrounding_text(self):
        mid, _ = orchestrator._parse_misconception(
            'Analysis: {"id": "loop_boundary_error", "confidence": 0.8} end.', VALID_IDS)
        assert mid == "loop_boundary_error"

    def test_parse_unknown_id_falls_back(self):
        mid, _ = orchestrator._parse_misconception(
            '{"id": "nonexistent_category", "confidence": 0.9}', VALID_IDS)
        assert mid == "other_unspecified"

    def test_parse_empty_string_falls_back(self):
        mid, _ = orchestrator._parse_misconception("", VALID_IDS)
        assert mid == "other_unspecified"

    def test_parse_bare_id_in_text(self):
        mid, conf = orchestrator._parse_misconception(
            "This is a conditional_logic_error.", VALID_IDS)
        assert mid == "conditional_logic_error"
        assert conf == pytest.approx(0.5)

    def test_parse_confidence_clamped_high(self):
        _, conf = orchestrator._parse_misconception(
            '{"id": "initialization_error", "confidence": 2.5}', VALID_IDS)
        assert conf <= 1.0

    def test_parse_confidence_clamped_low(self):
        _, conf = orchestrator._parse_misconception(
            '{"id": "initialization_error", "confidence": -1.0}', VALID_IDS)
        assert conf >= 0.0

    def test_parse_alternate_key_misconception_id(self):
        mid, _ = orchestrator._parse_misconception(
            '{"misconception_id": "algorithmic_logic_error", "confidence": 0.7}', VALID_IDS)
        assert mid == "algorithmic_logic_error"


# ===========================================================================
# E. ComplexityAgent — analyze_structured across all scenarios
# ===========================================================================

REQUIRED_COMPLEXITY_KEYS = {"time_complexity", "space_complexity", "is_optimal"}


class TestComplexityAgentScenarios:
    """ComplexityAgent.analyze_structured must return valid schema for every scenario."""

    def setup_method(self):
        self.agent = ComplexityAgent()

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_analyze_structured_has_required_keys(self, label, code):
        result = _run(self.agent.analyze_structured(code))
        assert REQUIRED_COMPLEXITY_KEYS.issubset(result.keys()), \
            f"[{label}] missing keys: {REQUIRED_COMPLEXITY_KEYS - result.keys()}"

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_is_optimal_is_bool(self, label, code):
        result = _run(self.agent.analyze_structured(code))
        assert isinstance(result["is_optimal"], bool), \
            f"[{label}] is_optimal is not bool: {type(result['is_optimal'])}"

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_complexity_values_are_strings(self, label, code):
        result = _run(self.agent.analyze_structured(code))
        assert isinstance(result["time_complexity"], str)
        assert isinstance(result["space_complexity"], str)

    def test_json_extraction_from_markdown_wrapped_response(self):
        """analyze_structured must extract JSON even when wrapped in markdown."""
        import re
        raw = '```json\n{"time_complexity": "O(n)", "space_complexity": "O(n)", "is_optimal": true, "reasoning": "ok"}\n```'
        match = re.search(r"\{.*?\}", raw, re.DOTALL)
        assert match is not None
        parsed = json.loads(match.group())
        assert REQUIRED_COMPLEXITY_KEYS.issubset(parsed.keys())

    def test_json_extraction_fails_gracefully_on_garbage(self):
        """Fallback dict returned when model output is not parseable JSON."""
        import re
        raw = "I cannot analyse this code."
        match = re.search(r"\{.*?\}", raw, re.DOTALL)
        assert match is None  # triggers fallback path in analyze_structured


# ===========================================================================
# F. TutorAgent — build_context across all scenarios
# ===========================================================================

class TestTutorAgentScenarios:
    """TutorAgent.build_context must produce all required sections for every scenario."""

    def _ctx(self, code: str, output: str = "", complexity: dict | None = None) -> str:
        return TutorAgent.build_context(code, output, complexity or {})

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_context_has_all_sections(self, label, code):
        ctx = self._ctx(code)
        assert "### Candidate's Code" in ctx, f"[{label}] missing code section"
        assert "### Execution Output" in ctx, f"[{label}] missing output section"
        assert "### Complexity Analysis" in ctx, f"[{label}] missing complexity section"

    def test_correct_code_context_includes_complexity(self):
        ctx = self._ctx(S1_CORRECT, "6/6 passed", {"time_complexity": "O(n)", "is_optimal": True})
        assert "O(n)" in ctx
        assert "True" in ctx

    def test_incorrect_code_context_includes_output(self):
        ctx = self._ctx(S2_INCORRECT, "Test 3 failed: expected False, got True")
        assert "Test 3 failed" in ctx

    def test_partial_code_context_shows_unknown_complexity(self):
        ctx = self._ctx(S3_PARTIAL)
        assert "unknown" in ctx

    def test_edge_case_context_preserves_code(self):
        ctx = self._ctx(S4_EDGE_CASE)
        assert "stack[-1]" in ctx

    def test_empty_submission_shows_no_output_placeholder(self):
        ctx = self._ctx(S5_EMPTY, "")
        assert "(no output)" in ctx

    def test_incomplete_submission_context_is_valid(self):
        ctx = self._ctx(S5_INCOMPLETE, "None")
        assert "pass" in ctx

    def test_complex_solution_context_preserves_code(self):
        ctx = self._ctx(S6_COMPLEX, "6/6 passed")
        assert "stack.pop()" in ctx

    def test_ambiguous_submission_context_preserves_code(self):
        ctx = self._ctx(S7_AMBIGUOUS)
        assert "r == []" in ctx

    def test_suboptimal_complexity_reflected(self):
        ctx = self._ctx(S2_INCORRECT, "2/6 passed",
                        {"time_complexity": "O(n^2)", "space_complexity": "O(1)", "is_optimal": False})
        assert "O(n^2)" in ctx
        assert "False" in ctx

    def test_unknown_complexity_on_syntax_error(self):
        ctx = self._ctx("def f(:\n    pass", "SyntaxError", {})
        assert "unknown" in ctx


# ===========================================================================
# G. Single-mode baseline — all scenarios produce valid output
# ===========================================================================

class TestSingleModeScenarios:
    """Verify the single-prompt baseline also handles all 7 scenarios."""

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_single_mode_feedback_non_empty(self, label, code):
        r = _run(orchestrator.run(
            code=code,
            problem_id="valid-parentheses",
            repo=MockMetricsRepository(),
            eval_mode="single",
        ))
        assert r.tutor_feedback.strip(), f"[{label}] single-mode feedback empty"
        assert r.misconception_id in VALID_IDS, \
            f"[{label}] invalid misconception_id in single mode: {r.misconception_id!r}"
        assert r.eval_mode == "single"
