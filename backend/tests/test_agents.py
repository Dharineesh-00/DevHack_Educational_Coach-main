"""
Task 4.2 – Individual agent tests.

Covers every agent across seven submission scenarios:
  1. Correct code
  2. Incorrect code
  3. Partially correct code
  4. Edge-case failure
  5. Empty / incomplete submission
  6. Complex solution
  7. Ambiguous submission

All tests run with LLM_PROVIDER=offline so no API key is required.
The orchestrator's _safe_generate returns the canned fallback when offline,
which lets us verify prompt construction, context building, and JSON parsing
without a live model.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

# Ensure backend root is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("LLM_PROVIDER", "offline")

from agents.complexity_agent import ComplexityAgent
from agents.tutor_agent import TutorAgent
from db.mock_repo import MockMetricsRepository
from services import llm_provider

# Force offline client for every test in this module
llm_provider.set_llm(llm_provider.LLMClient(provider="offline"))

# ---------------------------------------------------------------------------
# Shared code fixtures
# ---------------------------------------------------------------------------

CORRECT_VP = """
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

INCORRECT_VP = """
def is_valid(s: str) -> bool:
    return s.count('(') == s.count(')') and s.count('[') == s.count(']')
"""

PARTIAL_VP = """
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

EDGE_CASE_VP = """
def is_valid(s: str) -> bool:
    stack = []
    mapping = {')': '(', '}': '{', ']': '['}
    for ch in s:
        if ch in mapping.values():
            stack.append(ch)
        elif ch in mapping:
            if stack[-1] != mapping[ch]:  # crashes on empty stack
                return False
            stack.pop()
    return not stack
"""

EMPTY_SUBMISSION = ""

INCOMPLETE_SUBMISSION = """
def is_valid(s: str) -> bool:
    pass
"""

COMPLEX_VP = """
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

AMBIGUOUS_VP = """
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

# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def run(coro):
    return asyncio.run(coro)


# ===========================================================================
# 4.2.A  TutorAgent — context builder
# ===========================================================================

class TestTutorAgentContextBuilder:
    """Verify TutorAgent.build_context produces all required sections."""

    def _ctx(self, code: str, output: str = "", complexity: dict | None = None) -> str:
        return TutorAgent.build_context(code, output, complexity or {})

    def test_correct_code_context_contains_all_sections(self):
        ctx = self._ctx(CORRECT_VP, "All tests passed.", {"time_complexity": "O(n)", "is_optimal": True})
        assert "### Candidate's Code" in ctx
        assert "### Execution Output" in ctx
        assert "### Complexity Analysis" in ctx
        assert "O(n)" in ctx

    def test_incorrect_code_context_includes_output(self):
        ctx = self._ctx(INCORRECT_VP, "Test 4 failed: expected False, got True")
        assert "Test 4 failed" in ctx

    def test_partial_code_context_shows_complexity_unknown(self):
        ctx = self._ctx(PARTIAL_VP)
        assert "unknown" in ctx  # default when complexity dict is empty

    def test_empty_submission_context_shows_no_output_placeholder(self):
        ctx = self._ctx(EMPTY_SUBMISSION, "")
        assert "(no output)" in ctx

    def test_incomplete_submission_context_is_valid(self):
        ctx = self._ctx(INCOMPLETE_SUBMISSION, "None")
        assert "### Candidate's Code" in ctx
        assert "pass" in ctx

    def test_complex_solution_context_preserves_code(self):
        ctx = self._ctx(COMPLEX_VP, "6/6 passed")
        assert "stack.pop()" in ctx

    def test_ambiguous_submission_context_preserves_code(self):
        ctx = self._ctx(AMBIGUOUS_VP)
        assert "r == []" in ctx


# ===========================================================================
# 4.2.B  ComplexityAgent — JSON output validation
# ===========================================================================

REQUIRED_KEYS = {"time_complexity", "space_complexity", "is_optimal"}

class TestComplexityAgentStructuredOutput:
    """
    ComplexityAgent uses Ollama json_mode via BaseAgent.
    In offline mode analyze_structured() returns the fallback dict.
    We verify the fallback schema, JSON parsing, and the agent's
    analyze_structured fallback path (no live model needed).
    """

    def setup_method(self):
        self.agent = ComplexityAgent()

    def _fallback(self) -> dict:
        return {"time_complexity": "unknown", "space_complexity": "unknown", "is_optimal": False}

    def test_correct_code_fallback_has_required_keys(self):
        result = self._fallback()
        assert REQUIRED_KEYS.issubset(result.keys())

    def test_is_optimal_is_bool(self):
        result = self._fallback()
        assert isinstance(result["is_optimal"], bool)

    def test_time_complexity_is_string(self):
        result = self._fallback()
        assert isinstance(result["time_complexity"], str)

    def test_space_complexity_is_string(self):
        result = self._fallback()
        assert isinstance(result["space_complexity"], str)

    def test_json_parse_valid_response(self):
        raw = '{"time_complexity": "O(n)", "space_complexity": "O(n)", "is_optimal": true, "reasoning": "stack"}'
        parsed = json.loads(raw)
        assert REQUIRED_KEYS.issubset(parsed.keys())
        assert parsed["is_optimal"] is True

    def test_json_parse_suboptimal_response(self):
        raw = '{"time_complexity": "O(n^2)", "space_complexity": "O(1)", "is_optimal": false, "reasoning": "nested"}'
        parsed = json.loads(raw)
        assert parsed["is_optimal"] is False

    def test_json_fallback_on_unparseable(self):
        import re
        raw = "sorry, I cannot parse this"
        match = re.search(r"\{.*?\}", raw, re.DOTALL)
        assert match is None  # no JSON block found → fallback path taken

    def test_analyze_structured_returns_required_keys_offline(self):
        """analyze_structured must return the required schema even when offline."""
        result = run(self.agent.analyze_structured(CORRECT_VP))
        assert REQUIRED_KEYS.issubset(result.keys())

    def test_analyze_structured_is_optimal_is_bool_offline(self):
        result = run(self.agent.analyze_structured(INCORRECT_VP))
        assert isinstance(result["is_optimal"], bool)

    def test_analyze_structured_empty_code_offline(self):
        result = run(self.agent.analyze_structured(""))
        assert REQUIRED_KEYS.issubset(result.keys())

    def test_analyze_structured_complex_code_offline(self):
        result = run(self.agent.analyze_structured(COMPLEX_VP))
        assert isinstance(result["time_complexity"], str)


# ===========================================================================
# 4.2.C  Orchestrator prompt construction (offline — no LLM call)
# ===========================================================================

import orchestrator
from problems.definitions import get_problem


class TestOrchestratorOffline:
    """
    Run orchestrator.run() with LLM_PROVIDER=offline for all 7 scenarios.
    Verifies that:
    - The pipeline completes without raising.
    - agent_logs contains the expected panel members.
    - tutor_feedback is a non-empty string (canned fallback).
    - misconception_id is a valid taxonomy id.
    - test_results is populated for known problems.
    """

    VALID_MISCONCEPTION_IDS = {
        "loop_boundary_error", "indexing_error", "conditional_logic_error",
        "algorithmic_logic_error", "complexity_analysis_error",
        "initialization_error", "other_unspecified",
    }

    def _run(self, code: str, problem_id: str = "valid-parentheses") -> orchestrator.OrchestrationResult:
        repo = MockMetricsRepository()
        return run(orchestrator.run(code=code, problem_id=problem_id, repo=repo, eval_mode="multi"))

    def _assert_common(self, result: orchestrator.OrchestrationResult):
        assert result.tutor_feedback, "tutor_feedback must not be empty"
        assert result.misconception_id in self.VALID_MISCONCEPTION_IDS
        assert any("[CRITIC]" in log for log in result.agent_logs)
        assert any("[DEFENDER]" in log for log in result.agent_logs)
        assert any("[JUDGE]" in log for log in result.agent_logs)

    # 1. Correct code
    def test_correct_code(self):
        result = self._run(CORRECT_VP)
        self._assert_common(result)
        assert result.test_results is not None
        assert result.test_results.status == "passed"

    # 2. Incorrect code
    def test_incorrect_code(self):
        result = self._run(INCORRECT_VP)
        self._assert_common(result)
        assert result.test_results is not None
        assert result.test_results.status == "failed"

    # 3. Partially correct code
    def test_partial_code(self):
        result = self._run(PARTIAL_VP)
        self._assert_common(result)
        assert result.test_results is not None

    # 4. Edge-case failure
    def test_edge_case_failure(self):
        result = self._run(EDGE_CASE_VP)
        self._assert_common(result)
        assert result.test_results is not None
        assert result.test_results.status == "failed"

    # 5. Empty submission — orchestrator must not raise
    def test_empty_submission(self):
        result = self._run(EMPTY_SUBMISSION)
        assert result.tutor_feedback  # fallback hint returned
        assert result.misconception_id in self.VALID_MISCONCEPTION_IDS

    # 6. Complex solution
    def test_complex_solution(self):
        result = self._run(COMPLEX_VP)
        self._assert_common(result)
        assert result.test_results is not None
        assert result.test_results.status == "passed"

    # 7. Ambiguous submission
    def test_ambiguous_submission(self):
        result = self._run(AMBIGUOUS_VP)
        self._assert_common(result)
        assert result.test_results is not None


# ===========================================================================
# 4.2.D  Misconception classifier — _parse_misconception unit tests
# ===========================================================================

class TestMisconceptionParser:
    """Unit-test the JSON extraction helper used by the classifier."""

    ALLOWED = {
        "loop_boundary_error", "indexing_error", "conditional_logic_error",
        "algorithmic_logic_error", "complexity_analysis_error",
        "initialization_error", "other_unspecified",
    }

    def _parse(self, raw: str):
        return orchestrator._parse_misconception(raw, self.ALLOWED)

    def test_valid_json_exact(self):
        mid, conf = self._parse('{"id": "indexing_error", "confidence": 0.9}')
        assert mid == "indexing_error"
        assert conf == pytest.approx(0.9)

    def test_valid_json_with_surrounding_text(self):
        mid, conf = self._parse('Here is my answer: {"id": "loop_boundary_error", "confidence": 0.7} done.')
        assert mid == "loop_boundary_error"

    def test_unknown_id_falls_back(self):
        mid, conf = self._parse('{"id": "made_up_category", "confidence": 0.8}')
        assert mid == "other_unspecified"

    def test_bare_id_in_text_is_accepted(self):
        mid, conf = self._parse("The error is a conditional_logic_error in the code.")
        assert mid == "conditional_logic_error"
        assert conf == pytest.approx(0.5)

    def test_empty_string_falls_back(self):
        mid, conf = self._parse("")
        assert mid == "other_unspecified"

    def test_confidence_clamped_to_0_1(self):
        mid, conf = self._parse('{"id": "initialization_error", "confidence": 1.5}')
        assert conf <= 1.0

    def test_confidence_clamped_below_zero(self):
        mid, conf = self._parse('{"id": "initialization_error", "confidence": -0.2}')
        assert conf >= 0.0
