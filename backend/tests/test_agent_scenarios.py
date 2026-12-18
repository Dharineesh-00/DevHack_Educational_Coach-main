"""
Task 4.2 – Individual agent tests across all seven submission scenarios.

Scenarios
---------
1. Correct code
2. Incorrect code
3. Partially correct code
4. Edge-case failure
5. Empty submission
6. Incomplete submission (stub)
7. Complex solution
8. Ambiguous submission

Agents under test
-----------------
A. Critic        – log presence, non-empty content, test-status contract
B. Defender      – log presence, non-empty content
C. Judge         – tutor_feedback non-empty, log present, recurrence escalation
D. Misconception Classifier – valid taxonomy id, confidence in [0,1],
                              _parse_misconception / _parse_classifier_reply unit tests,
                              weighted_confidence formula
E. ComplexityAgent – analyze_structured schema, offline fallback, JSON extraction
F. TutorAgent    – build_context sections, attempt escalation, problem_title injection
G. Single-mode   – all scenarios produce valid output in eval_mode=single

All tests run with LLM_PROVIDER=offline — no API key required.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("LLM_PROVIDER", "offline")

import orchestrator
from agents.complexity_agent import ComplexityAgent
from agents.tutor_agent import TutorAgent
from db.mock_repo import MockMetricsRepository
from problems.misconceptions import FALLBACK_ID, TAXONOMY_IDS
from services import llm_provider

llm_provider.set_llm(llm_provider.LLMClient(provider="offline"))

VALID_IDS = set(TAXONOMY_IDS)

# ---------------------------------------------------------------------------
# Scenario fixtures  (valid-parentheses problem)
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

S6_INCOMPLETE = """
def is_valid(s: str) -> bool:
    pass
"""

S7_COMPLEX = """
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

S8_AMBIGUOUS = """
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
    ("incomplete", S6_INCOMPLETE),
    ("complex",    S7_COMPLEX),
    ("ambiguous",  S8_AMBIGUOUS),
]
SCENARIO_IDS   = [s[0] for s in SCENARIOS]
SCENARIO_CODES = [s[1] for s in SCENARIOS]


def _run(coro):
    return asyncio.run(coro)


def _orchestrate(code: str, problem_id: str = "valid-parentheses",
                 repo=None) -> orchestrator.OrchestrationResult:
    return _run(orchestrator.run(
        code=code,
        problem_id=problem_id,
        repo=repo or MockMetricsRepository(),
        eval_mode="multi",
    ))


# ===========================================================================
# A. Critic agent
# ===========================================================================

class TestCriticAgent:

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

    def test_correct_code_tests_pass(self):
        r = _orchestrate(S1_CORRECT)
        assert r.test_results is not None
        assert r.test_results.status == "passed"

    def test_incorrect_code_tests_fail(self):
        r = _orchestrate(S2_INCORRECT)
        assert r.test_results is not None
        assert r.test_results.status == "failed"

    def test_partial_code_tests_fail(self):
        r = _orchestrate(S3_PARTIAL)
        assert r.test_results is not None
        assert r.test_results.status == "failed"

    def test_edge_case_tests_fail(self):
        r = _orchestrate(S4_EDGE_CASE)
        assert r.test_results is not None
        assert r.test_results.status == "failed"

    def test_empty_submission_no_crash(self):
        r = _orchestrate(S5_EMPTY)
        assert r.tutor_feedback  # fallback hint, no exception

    def test_incomplete_submission_critic_present(self):
        r = _orchestrate(S6_INCOMPLETE)
        assert any(l.startswith("[CRITIC]") for l in r.agent_logs)

    def test_complex_solution_tests_pass(self):
        r = _orchestrate(S7_COMPLEX)
        assert r.test_results is not None
        assert r.test_results.status == "passed"

    def test_ambiguous_submission_critic_present(self):
        r = _orchestrate(S8_AMBIGUOUS)
        assert any(l.startswith("[CRITIC]") for l in r.agent_logs)


# ===========================================================================
# B. Defender agent
# ===========================================================================

class TestDefenderAgent:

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

    def test_defender_present_on_complex_solution(self):
        r = _orchestrate(S7_COMPLEX)
        assert any(l.startswith("[DEFENDER]") for l in r.agent_logs)


# ===========================================================================
# C. Judge agent
# ===========================================================================

class TestJudgeAgent:

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_judge_feedback_non_empty(self, label, code):
        r = _orchestrate(code)
        assert r.tutor_feedback.strip(), f"[{label}] tutor_feedback is empty"

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_judge_log_or_feedback_present(self, label, code):
        r = _orchestrate(code)
        has_judge = any(l.startswith("[JUDGE]") for l in r.agent_logs)
        assert has_judge or r.tutor_feedback.strip(), \
            f"[{label}] neither JUDGE log nor tutor_feedback present"

    def test_judge_feedback_matches_judge_log(self):
        r = _orchestrate(S2_INCORRECT)
        judge_logs = [l for l in r.agent_logs if l.startswith("[JUDGE]")]
        if judge_logs:
            assert r.tutor_feedback in judge_logs[0]

    def test_judge_escalates_recurrence_count(self):
        repo = MockMetricsRepository()
        r1 = _run(orchestrator.run(code=S2_INCORRECT, problem_id="valid-parentheses",
                                   repo=repo, eval_mode="multi"))
        r2 = _run(orchestrator.run(code=S2_INCORRECT, problem_id="valid-parentheses",
                                   repo=repo, eval_mode="multi"))
        assert r2.tutor_feedback.strip()
        assert r2.recurrence_count >= r1.recurrence_count

    def test_judge_third_occurrence_streak_flag(self):
        repo = MockMetricsRepository()
        for _ in range(3):
            r = _run(orchestrator.run(code=S2_INCORRECT, problem_id="valid-parentheses",
                                      repo=repo, eval_mode="multi"))
        assert r.same_misconception_streak is True

    def test_judge_correct_code_feedback_non_empty(self):
        r = _orchestrate(S1_CORRECT)
        assert r.tutor_feedback.strip()

    def test_judge_complex_solution_feedback_non_empty(self):
        r = _orchestrate(S7_COMPLEX)
        assert r.tutor_feedback.strip()

    def test_judge_empty_submission_feedback_non_empty(self):
        r = _orchestrate(S5_EMPTY)
        assert r.tutor_feedback.strip()


# ===========================================================================
# D. Misconception Classifier
# ===========================================================================

class TestMisconceptionClassifier:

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

    # --- _parse_misconception unit tests ---

    def test_parse_exact_json(self):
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
        assert mid == FALLBACK_ID

    def test_parse_empty_string_falls_back(self):
        mid, _ = orchestrator._parse_misconception("", VALID_IDS)
        assert mid == FALLBACK_ID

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

    # --- _parse_classifier_reply (3-tuple with line) ---

    def test_classifier_reply_extracts_line(self):
        mid, conf, line = orchestrator._parse_classifier_reply(
            '{"id": "indexing_error", "confidence": 0.85, "line": 7}', VALID_IDS)
        assert mid == "indexing_error"
        assert line == 7

    def test_classifier_reply_null_line(self):
        mid, conf, line = orchestrator._parse_classifier_reply(
            '{"id": "initialization_error", "confidence": 0.6, "line": null}', VALID_IDS)
        assert line is None

    def test_classifier_reply_invalid_line_is_none(self):
        _, _, line = orchestrator._parse_classifier_reply(
            '{"id": "loop_boundary_error", "confidence": 0.7, "line": "bad"}', VALID_IDS)
        assert line is None

    # --- weighted_confidence formula ---

    def test_weighted_confidence_all_evidence(self):
        from services.test_runner import TestResults, TestSummary, ExecutionDetail
        tr = TestResults(
            problem_id="valid_parentheses", status="failed", reason="test_failure",
            passed=2, total=6, failed=4,
            summary=TestSummary(passed=2, total=6, failed=4),
            execution=ExecutionDetail(success=False, stdout="", stderr="", exit_code=1),
        )
        c, ev_line, band = orchestrator.weighted_confidence(0.9, 3, S2_INCORRECT, tr)
        assert 0.0 <= c <= 1.0
        assert band in ("high", "moderate", "low")
        assert ev_line >= 1

    def test_weighted_confidence_passed_tests(self):
        from services.test_runner import TestResults, TestSummary, ExecutionDetail
        tr = TestResults(
            problem_id="valid_parentheses", status="passed", reason="all_tests_passed",
            passed=6, total=6, failed=0,
            summary=TestSummary(passed=6, total=6, failed=0),
            execution=ExecutionDetail(success=True, stdout="", stderr="", exit_code=0),
        )
        c, _, _ = orchestrator.weighted_confidence(1.0, 2, S1_CORRECT, tr)
        # E=0.5 when all pass; C = 0.4*1.0 + 0.3*1.0 + 0.3*0.5 = 0.85
        assert c == pytest.approx(0.85, abs=0.01)

    def test_weighted_confidence_no_test_results(self):
        c, _, _ = orchestrator.weighted_confidence(0.8, None, S2_INCORRECT, None)
        # E=0.0, S=0.0 (line=None); C = 0.4*0.8 = 0.32
        assert c == pytest.approx(0.32, abs=0.01)

    def test_weighted_confidence_invalid_line_uses_first_code_line(self):
        from services.test_runner import TestResults, TestSummary, ExecutionDetail
        tr = TestResults(
            problem_id="valid_parentheses", status="failed", reason="test_failure",
            passed=0, total=6, failed=6,
            summary=TestSummary(passed=0, total=6, failed=6),
            execution=ExecutionDetail(success=False, stdout="", stderr="", exit_code=1),
        )
        _, ev_line, _ = orchestrator.weighted_confidence(0.5, 999, S2_INCORRECT, tr)
        assert ev_line >= 1  # falls back to first non-blank line


# ===========================================================================
# E. ComplexityAgent
# ===========================================================================

REQUIRED_COMPLEXITY_KEYS = {"time_complexity", "space_complexity", "is_optimal"}


class TestComplexityAgentScenarios:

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

    def test_analyze_structured_with_problem_title(self):
        result = _run(self.agent.analyze_structured(
            S1_CORRECT, problem_title="Valid Parentheses", problem_difficulty="Easy"))
        assert REQUIRED_COMPLEXITY_KEYS.issubset(result.keys())

    def test_json_extraction_from_markdown_wrapped_response(self):
        raw = '```json\n{"time_complexity": "O(n)", "space_complexity": "O(n)", "is_optimal": true, "reasoning": "ok"}\n```'
        match = re.search(r"\{.*?\}", raw, re.DOTALL)
        assert match is not None
        parsed = json.loads(match.group())
        assert REQUIRED_COMPLEXITY_KEYS.issubset(parsed.keys())

    def test_json_extraction_fails_gracefully_on_garbage(self):
        raw = "I cannot analyse this code."
        match = re.search(r"\{.*?\}", raw, re.DOTALL)
        assert match is None  # triggers fallback path in analyze_structured

    def test_fallback_dict_schema(self):
        fallback = {"time_complexity": "unknown", "space_complexity": "unknown", "is_optimal": False}
        assert REQUIRED_COMPLEXITY_KEYS.issubset(fallback.keys())
        assert isinstance(fallback["is_optimal"], bool)

    def test_suboptimal_json_parsed_correctly(self):
        raw = '{"time_complexity": "O(n^2)", "space_complexity": "O(1)", "is_optimal": false, "reasoning": "nested loop"}'
        parsed = json.loads(raw)
        assert parsed["is_optimal"] is False
        assert parsed["time_complexity"] == "O(n^2)"


# ===========================================================================
# F. TutorAgent — build_context
# ===========================================================================

class TestTutorAgentScenarios:

    def _ctx(self, code: str, output: str = "", complexity: dict | None = None,
             attempt: int = 1, title: str = "") -> str:
        return TutorAgent.build_context(code, output, complexity or {},
                                        attempt_number=attempt, problem_title=title)

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_context_has_all_sections(self, label, code):
        ctx = self._ctx(code)
        assert "### Candidate's Code" in ctx, f"[{label}] missing code section"
        assert "### Execution Output" in ctx, f"[{label}] missing output section"
        assert "### Complexity Analysis" in ctx, f"[{label}] missing complexity section"

    def test_correct_code_context_includes_complexity(self):
        ctx = self._ctx(S1_CORRECT, "6/6 passed",
                        {"time_complexity": "O(n)", "is_optimal": True})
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

    def test_incomplete_submission_context_contains_pass(self):
        ctx = self._ctx(S6_INCOMPLETE, "None")
        assert "pass" in ctx

    def test_complex_solution_context_preserves_code(self):
        ctx = self._ctx(S7_COMPLEX, "6/6 passed")
        assert "stack.pop()" in ctx

    def test_ambiguous_submission_context_preserves_code(self):
        ctx = self._ctx(S8_AMBIGUOUS)
        assert "r == []" in ctx

    def test_suboptimal_complexity_reflected(self):
        ctx = self._ctx(S2_INCORRECT, "2/6 passed",
                        {"time_complexity": "O(n^2)", "space_complexity": "O(1)", "is_optimal": False})
        assert "O(n^2)" in ctx
        assert "False" in ctx

    def test_problem_title_injected_in_context(self):
        ctx = self._ctx(S1_CORRECT, title="Valid Parentheses")
        assert "Valid Parentheses" in ctx

    def test_attempt_number_injected_in_context(self):
        ctx = self._ctx(S2_INCORRECT, attempt=3)
        assert "3" in ctx

    def test_attempt_1_context_valid(self):
        ctx = self._ctx(S3_PARTIAL, attempt=1)
        assert "### Attempt number: 1" in ctx

    def test_attempt_2_context_valid(self):
        ctx = self._ctx(S3_PARTIAL, attempt=2)
        assert "### Attempt number: 2" in ctx

    def test_syntax_error_code_shows_unknown_complexity(self):
        ctx = self._ctx("def f(:\n    pass", "SyntaxError", {})
        assert "unknown" in ctx

    def test_line_numbers_present_in_context(self):
        ctx = self._ctx(S1_CORRECT)
        assert "1|" in ctx or "  1|" in ctx


# ===========================================================================
# G. Single-mode baseline
# ===========================================================================

class TestSingleModeScenarios:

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

    @pytest.mark.parametrize("label,code", SCENARIOS, ids=SCENARIO_IDS)
    def test_single_mode_confidence_in_range(self, label, code):
        r = _run(orchestrator.run(
            code=code,
            problem_id="valid-parentheses",
            repo=MockMetricsRepository(),
            eval_mode="single",
        ))
        assert 0.0 <= r.misconception_confidence <= 1.0

    def test_single_mode_no_critic_defender_logs(self):
        r = _run(orchestrator.run(
            code=S2_INCORRECT,
            problem_id="valid-parentheses",
            repo=MockMetricsRepository(),
            eval_mode="single",
        ))
        assert not any(l.startswith("[CRITIC]") for l in r.agent_logs)
        assert not any(l.startswith("[DEFENDER]") for l in r.agent_logs)
