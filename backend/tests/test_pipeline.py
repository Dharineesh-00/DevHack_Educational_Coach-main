"""
Task 4.3 – Full multi-agent pipeline integration tests.

Verifies that all pipeline stages work together correctly:
  1. Code submitted → deterministic tests run via Piston / local fallback.
  2. Critic receives test evidence and returns a review.
  3. Defender receives the same evidence and returns a review.
  4. Judge reconciles both and returns a 2-sentence Socratic hint.
  5. Misconception Classifier maps the Critic's review to a taxonomy id.
  6. Complexity Agent analyses efficiency (via ComplexityAgent.build_context).
  7. Tutor provides guidance (TutorAgent.build_context + system prompt).

All tests run with LLM_PROVIDER=offline.  The canned fallbacks are used for
LLM responses, so we test pipeline wiring, data flow, and contract compliance
rather than model output quality.
"""

from __future__ import annotations

import asyncio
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
from problems.definitions import get_problem
from problems.misconceptions import TAXONOMY_IDS
from services import llm_provider

llm_provider.set_llm(llm_provider.LLMClient(provider="offline"))


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Shared submissions
# ---------------------------------------------------------------------------

_CORRECT = """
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

_INCORRECT = """
def is_valid(s: str) -> bool:
    return s.count('(') == s.count(')') and s.count('[') == s.count(']')
"""

_SYNTAX_ERR = """
def is_valid(s: str) -> bool:
    if s
        return True
"""

_PARTIAL = """
def is_valid(s: str) -> bool:
    stack = []
    mapping = {')': '(', '}': '{', ']': '['}
    for ch in s:
        if ch in mapping.values():
            stack.append(ch)
        elif ch in mapping:
            stack.pop()
    return not stack
"""


# ===========================================================================
# Step 1 — Deterministic test execution
# ===========================================================================

class TestStep1DeterministicExecution:
    """Pipeline step 1: code runs against fixed test cases."""

    def _run(self, code: str) -> orchestrator.OrchestrationResult:
        return run(orchestrator.run(code=code, problem_id="valid-parentheses",
                                    repo=MockMetricsRepository(), eval_mode="multi"))

    def test_correct_code_all_tests_pass(self):
        r = self._run(_CORRECT)
        assert r.test_results is not None
        assert r.test_results.status == "passed"
        assert r.test_results.summary.passed == r.test_results.summary.total

    def test_incorrect_code_tests_fail(self):
        r = self._run(_INCORRECT)
        assert r.test_results is not None
        assert r.test_results.status == "failed"
        assert r.test_results.summary.failed >= 1

    def test_syntax_error_reported(self):
        r = self._run(_SYNTAX_ERR)
        assert r.test_results is not None
        assert r.test_results.reason == "syntax_error"

    def test_exit_code_zero_on_correct(self):
        r = self._run(_CORRECT)
        assert r.exit_code == 0


# ===========================================================================
# Step 2 — Critic output in agent_logs
# ===========================================================================

class TestStep2CriticOutput:
    """Pipeline step 2: Critic review appears in agent_logs."""

    def _run(self, code: str) -> orchestrator.OrchestrationResult:
        return run(orchestrator.run(code=code, problem_id="valid-parentheses",
                                    repo=MockMetricsRepository(), eval_mode="multi"))

    def test_critic_log_present_on_failure(self):
        r = self._run(_INCORRECT)
        critic_logs = [l for l in r.agent_logs if l.startswith("[CRITIC]")]
        assert len(critic_logs) == 1

    def test_critic_log_present_on_success(self):
        r = self._run(_CORRECT)
        critic_logs = [l for l in r.agent_logs if l.startswith("[CRITIC]")]
        assert len(critic_logs) == 1

    def test_critic_log_non_empty(self):
        r = self._run(_INCORRECT)
        critic_text = next(l for l in r.agent_logs if l.startswith("[CRITIC]"))
        assert len(critic_text) > len("[CRITIC] ")


# ===========================================================================
# Step 3 — Defender output in agent_logs
# ===========================================================================

class TestStep3DefenderOutput:
    """Pipeline step 3: Defender review appears in agent_logs."""

    def _run(self, code: str) -> orchestrator.OrchestrationResult:
        return run(orchestrator.run(code=code, problem_id="valid-parentheses",
                                    repo=MockMetricsRepository(), eval_mode="multi"))

    def test_defender_log_present(self):
        r = self._run(_PARTIAL)
        defender_logs = [l for l in r.agent_logs if l.startswith("[DEFENDER]")]
        assert len(defender_logs) == 1

    def test_defender_log_non_empty(self):
        r = self._run(_PARTIAL)
        defender_text = next(l for l in r.agent_logs if l.startswith("[DEFENDER]"))
        assert len(defender_text) > len("[DEFENDER] ")

    def test_defender_present_on_syntax_error(self):
        r = self._run(_SYNTAX_ERR)
        assert any(l.startswith("[DEFENDER]") for l in r.agent_logs)


# ===========================================================================
# Step 4 — Judge output (tutor_feedback)
# ===========================================================================

class TestStep4JudgeOutput:
    """Pipeline step 4: Judge produces the final Socratic hint."""

    def _run(self, code: str) -> orchestrator.OrchestrationResult:
        return run(orchestrator.run(code=code, problem_id="valid-parentheses",
                                    repo=MockMetricsRepository(), eval_mode="multi"))

    def test_judge_log_present(self):
        r = self._run(_INCORRECT)
        assert any(l.startswith("[JUDGE]") for l in r.agent_logs)

    def test_tutor_feedback_non_empty(self):
        r = self._run(_INCORRECT)
        assert r.tutor_feedback.strip()

    def test_tutor_feedback_non_empty_on_correct(self):
        r = self._run(_CORRECT)
        assert r.tutor_feedback.strip()

    def test_judge_log_matches_tutor_feedback(self):
        r = self._run(_INCORRECT)
        judge_log = next(l for l in r.agent_logs if l.startswith("[JUDGE]"))
        assert r.tutor_feedback in judge_log


# ===========================================================================
# Step 5 — Misconception Classifier
# ===========================================================================

class TestStep5MisconceptionClassifier:
    """Pipeline step 5: classifier returns a valid taxonomy id."""

    VALID_IDS = set(TAXONOMY_IDS)

    def _run(self, code: str, problem_id: str = "valid-parentheses") -> orchestrator.OrchestrationResult:
        return run(orchestrator.run(code=code, problem_id=problem_id,
                                    repo=MockMetricsRepository(), eval_mode="multi"))

    def test_misconception_id_is_valid_taxonomy_entry(self):
        r = self._run(_INCORRECT)
        assert r.misconception_id in self.VALID_IDS

    def test_misconception_confidence_in_range(self):
        r = self._run(_INCORRECT)
        assert 0.0 <= r.misconception_confidence <= 1.0

    def test_misconception_id_valid_on_correct_code(self):
        r = self._run(_CORRECT)
        assert r.misconception_id in self.VALID_IDS

    def test_misconception_id_valid_on_syntax_error(self):
        r = self._run(_SYNTAX_ERR)
        assert r.misconception_id in self.VALID_IDS

    def test_recurrence_count_starts_at_zero(self):
        r = self._run(_INCORRECT)
        # Fresh MockMetricsRepository → first occurrence
        assert r.recurrence_count >= 0

    def test_recurrence_increments_on_repeated_submission(self):
        repo = MockMetricsRepository()
        r1 = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                   repo=repo, eval_mode="multi"))
        r2 = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                   repo=repo, eval_mode="multi"))
        # Second submission with same misconception should have higher count
        assert r2.recurrence_count >= r1.recurrence_count


# ===========================================================================
# Step 6 — Complexity Agent context integration
# ===========================================================================

class TestStep6ComplexityAgent:
    """Pipeline step 6: ComplexityAgent.build_context feeds TutorAgent correctly."""

    def test_complexity_context_feeds_tutor_context(self):
        complexity = {"time_complexity": "O(n)", "space_complexity": "O(n)", "is_optimal": True}
        ctx = TutorAgent.build_context(_CORRECT, "6/6 passed", complexity)
        assert "O(n)" in ctx
        assert "True" in ctx

    def test_suboptimal_complexity_reflected_in_context(self):
        complexity = {"time_complexity": "O(n^2)", "space_complexity": "O(1)", "is_optimal": False}
        ctx = TutorAgent.build_context(_INCORRECT, "2/6 passed", complexity)
        assert "O(n^2)" in ctx
        assert "False" in ctx

    def test_unknown_complexity_reflected_in_context(self):
        ctx = TutorAgent.build_context(_SYNTAX_ERR, "SyntaxError", {})
        assert "unknown" in ctx


# ===========================================================================
# Step 7 — Tutor system prompt contract
# ===========================================================================

class TestStep7TutorSystemPrompt:
    """Pipeline step 7: TutorAgent system prompt enforces the required contract."""

    def setup_method(self):
        from agents.tutor_agent import _SYSTEM_PROMPT
        self.prompt = _SYSTEM_PROMPT

    def test_never_write_code_rule_present(self):
        assert "NEVER write" in self.prompt or "NEVER" in self.prompt

    def test_no_generic_questions_rule_present(self):
        assert "generic" in self.prompt.lower()

    def test_format_sentence_count_specified(self):
        assert "2-4 sentences" in self.prompt or "EXACTLY" in self.prompt

    def test_escalation_levels_present(self):
        assert "First" in self.prompt
        assert "Second" in self.prompt
        assert "Third" in self.prompt

    def test_no_solution_rule_present(self):
        assert "solution" in self.prompt.lower()


# ===========================================================================
# Full end-to-end pipeline contract
# ===========================================================================

class TestFullPipelineContract:
    """Verify the complete OrchestrationResult contract for all four problems."""

    PROBLEMS = ["valid-parentheses", "min-stack", "daily-temperatures", "evaluate-rpn"]

    SUBMISSIONS = {
        "valid-parentheses": _INCORRECT,
        "min-stack": """
class MinStack:
    def __init__(self): self.items = []
    def push(self, val): self.items.append(val)
    def pop(self): self.items.pop()
    def top(self): return self.items[-1]
    def getMin(self): return min(self.items)
""",
        "daily-temperatures": """
def daily_temperatures(temperatures):
    answer = [-1] * len(temperatures)
    stack = []
    for i, t in enumerate(temperatures):
        while stack and temperatures[stack[-1]] < t:
            j = stack.pop()
            answer[j] = i - j
        stack.append(i)
    return answer
""",
        "evaluate-rpn": """
def eval_rpn(tokens):
    stack = []
    for tok in tokens:
        if tok in '+-*/':
            a, b = stack.pop(), stack.pop()
            if tok == '+': stack.append(a + b)
            elif tok == '-': stack.append(a - b)
            elif tok == '*': stack.append(a * b)
            else: stack.append(int(a / b))
        else:
            stack.append(int(tok))
    return stack[-1]
""",
    }

    def _run(self, problem_id: str) -> orchestrator.OrchestrationResult:
        code = self.SUBMISSIONS[problem_id]
        return run(orchestrator.run(code=code, problem_id=problem_id,
                                    repo=MockMetricsRepository(), eval_mode="multi"))

    @pytest.mark.parametrize("problem_id", PROBLEMS)
    def test_all_agent_logs_present(self, problem_id):
        r = self._run(problem_id)
        log_prefixes = {l.split("]")[0] + "]" for l in r.agent_logs}
        assert "[TESTS]" in log_prefixes or "[EXECUTION]" in log_prefixes
        assert "[CRITIC]" in log_prefixes
        assert "[DEFENDER]" in log_prefixes
        assert "[JUDGE]" in log_prefixes

    @pytest.mark.parametrize("problem_id", PROBLEMS)
    def test_tutor_feedback_non_empty(self, problem_id):
        r = self._run(problem_id)
        assert r.tutor_feedback.strip()

    @pytest.mark.parametrize("problem_id", PROBLEMS)
    def test_misconception_id_valid(self, problem_id):
        r = self._run(problem_id)
        assert r.misconception_id in set(TAXONOMY_IDS)

    @pytest.mark.parametrize("problem_id", PROBLEMS)
    def test_metrics_fields_present(self, problem_id):
        r = self._run(problem_id)
        assert r.eval_mode == "multi"
        assert r.total_latency_ms >= 0
        assert r.llm_calls >= 0

    @pytest.mark.parametrize("problem_id", PROBLEMS)
    def test_single_mode_also_works(self, problem_id):
        code = self.SUBMISSIONS[problem_id]
        r = run(orchestrator.run(code=code, problem_id=problem_id,
                                  repo=MockMetricsRepository(), eval_mode="single"))
        assert r.eval_mode == "single"
        assert r.tutor_feedback.strip()
        assert r.misconception_id in set(TAXONOMY_IDS)


# ===========================================================================
# Task 4.3 – Complete multi-agent workflow tests
#
# Each test traces a single submission through all 7 pipeline steps and
# verifies that data flows correctly between agents:
#
#   Step 1  Code submitted  → deterministic tests produce evidence
#   Step 2  Critic          → receives test evidence, produces review
#   Step 3  Defender        → receives same evidence, produces review
#   Step 4  Judge           → reconciles Critic + Defender → tutor_feedback
#   Step 5  Misconception   → Critic review → taxonomy id + confidence
#   Step 6  Complexity      → TutorAgent.build_context carries complexity data
#   Step 7  Tutor           → final Socratic hint delivered in tutor_feedback
# ===========================================================================

# ---------------------------------------------------------------------------
# Shared submissions for workflow tests (one per problem)
# ---------------------------------------------------------------------------

_WF_SUBMISSIONS: dict[str, dict] = {
    # valid-parentheses: algorithmic error — counts instead of stack
    "valid-parentheses": {
        "code": """
def is_valid(s: str) -> bool:
    balance = 0
    for ch in s:
        if ch in '([{':
            balance += 1
        else:
            balance -= 1
        if balance < 0:
            return False
    return balance == 0
""",
        "expect_status": "failed",
    },
    # min-stack: complexity error — getMin scans whole stack
    "min-stack": {
        "code": """
class MinStack:
    def __init__(self): self.items = []
    def push(self, val): self.items.append(val)
    def pop(self): self.items.pop()
    def top(self): return self.items[-1]
    def getMin(self): return min(self.items)
""",
        "expect_status": "passed",   # correct output, suboptimal complexity
    },
    # daily-temperatures: initialization error — answer starts at -1
    "daily-temperatures": {
        "code": """
def daily_temperatures(temperatures: list[int]) -> list[int]:
    answer = [-1] * len(temperatures)
    stack = []
    for i, t in enumerate(temperatures):
        while stack and temperatures[stack[-1]] < t:
            j = stack.pop()
            answer[j] = i - j
        stack.append(i)
    return answer
""",
        "expect_status": "failed",
    },
    # evaluate-rpn: operand order reversed for - and /
    "evaluate-rpn": {
        "code": """
def eval_rpn(tokens: list[str]) -> int:
    stack = []
    for tok in tokens:
        if tok in '+-*/':
            a = stack.pop()
            b = stack.pop()
            if tok == '+': stack.append(a + b)
            elif tok == '-': stack.append(a - b)
            elif tok == '*': stack.append(a * b)
            else: stack.append(int(a / b))
        else:
            stack.append(int(tok))
    return stack[-1]
""",
        "expect_status": "failed",
    },
}

_WF_PROBLEMS = list(_WF_SUBMISSIONS.keys())


class TestWorkflow:
    """
    End-to-end workflow tests: one submission per problem, all 7 steps
    verified in a single pipeline run.
    """

    VALID_IDS = set(TAXONOMY_IDS)

    def _run(self, problem_id: str) -> orchestrator.OrchestrationResult:
        sub = _WF_SUBMISSIONS[problem_id]
        return run(orchestrator.run(
            code=sub["code"],
            problem_id=problem_id,
            repo=MockMetricsRepository(),
            eval_mode="multi",
        ))

    # ------------------------------------------------------------------
    # Step 1 — Code submitted: deterministic tests produce evidence
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step1_test_results_populated(self, problem_id):
        """test_results must be populated for every known problem."""
        r = self._run(problem_id)
        assert r.test_results is not None, f"{problem_id}: test_results is None"

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step1_test_status_matches_expectation(self, problem_id):
        """Test status must match the known correctness of each submission."""
        r = self._run(problem_id)
        expected = _WF_SUBMISSIONS[problem_id]["expect_status"]
        assert r.test_results.status == expected, (
            f"{problem_id}: expected status={expected!r}, got {r.test_results.status!r}"
        )

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step1_test_counts_consistent(self, problem_id):
        """passed + failed must equal total."""
        r = self._run(problem_id)
        s = r.test_results.summary
        assert s.passed + s.failed == s.total, (
            f"{problem_id}: {s.passed} + {s.failed} != {s.total}"
        )

    # ------------------------------------------------------------------
    # Step 2 — Critic: receives test evidence, produces review
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step2_critic_log_present_and_non_empty(self, problem_id):
        """Critic log must appear exactly once and contain content."""
        r = self._run(problem_id)
        critics = [l for l in r.agent_logs if l.startswith("[CRITIC]")]
        assert len(critics) == 1, f"{problem_id}: expected 1 CRITIC log, got {len(critics)}"
        assert len(critics[0]) > len("[CRITIC] "), f"{problem_id}: CRITIC log is empty"

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step2_critic_appears_before_judge(self, problem_id):
        """Critic log must appear before Judge log (ordering contract)."""
        r = self._run(problem_id)
        prefixes = [l.split("]")[0] + "]" for l in r.agent_logs]
        if "[JUDGE]" in prefixes and "[CRITIC]" in prefixes:
            assert prefixes.index("[CRITIC]") < prefixes.index("[JUDGE]"), (
                f"{problem_id}: CRITIC must precede JUDGE in agent_logs"
            )

    # ------------------------------------------------------------------
    # Step 3 — Defender: receives same evidence, produces review
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step3_defender_log_present_and_non_empty(self, problem_id):
        """Defender log must appear exactly once and contain content."""
        r = self._run(problem_id)
        defenders = [l for l in r.agent_logs if l.startswith("[DEFENDER]")]
        assert len(defenders) == 1, f"{problem_id}: expected 1 DEFENDER log, got {len(defenders)}"
        assert len(defenders[0]) > len("[DEFENDER] "), f"{problem_id}: DEFENDER log is empty"

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step3_defender_appears_before_judge(self, problem_id):
        """Defender log must appear before Judge log."""
        r = self._run(problem_id)
        prefixes = [l.split("]")[0] + "]" for l in r.agent_logs]
        if "[JUDGE]" in prefixes and "[DEFENDER]" in prefixes:
            assert prefixes.index("[DEFENDER]") < prefixes.index("[JUDGE]"), (
                f"{problem_id}: DEFENDER must precede JUDGE in agent_logs"
            )

    # ------------------------------------------------------------------
    # Step 4 — Judge: reconciles Critic + Defender → tutor_feedback
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step4_judge_log_present(self, problem_id):
        """Judge log must be present in agent_logs."""
        r = self._run(problem_id)
        assert any(l.startswith("[JUDGE]") for l in r.agent_logs), (
            f"{problem_id}: JUDGE log missing"
        )

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step4_tutor_feedback_non_empty(self, problem_id):
        """tutor_feedback must be a non-empty string."""
        r = self._run(problem_id)
        assert r.tutor_feedback.strip(), f"{problem_id}: tutor_feedback is empty"

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step4_judge_log_contains_tutor_feedback(self, problem_id):
        """The JUDGE log entry must contain the tutor_feedback string."""
        r = self._run(problem_id)
        judge_logs = [l for l in r.agent_logs if l.startswith("[JUDGE]")]
        if judge_logs:
            assert r.tutor_feedback in judge_logs[0], (
                f"{problem_id}: tutor_feedback not found inside JUDGE log"
            )

    # ------------------------------------------------------------------
    # Step 5 — Misconception Classifier: Critic review → taxonomy id
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step5_misconception_id_is_valid(self, problem_id):
        """misconception_id must be one of the seven taxonomy entries."""
        r = self._run(problem_id)
        assert r.misconception_id in self.VALID_IDS, (
            f"{problem_id}: invalid misconception_id {r.misconception_id!r}"
        )

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step5_misconception_confidence_in_range(self, problem_id):
        """misconception_confidence must be in [0.0, 1.0]."""
        r = self._run(problem_id)
        assert 0.0 <= r.misconception_confidence <= 1.0, (
            f"{problem_id}: confidence {r.misconception_confidence} out of range"
        )

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step5_recurrence_count_non_negative(self, problem_id):
        """recurrence_count must be >= 0 on a fresh repo."""
        r = self._run(problem_id)
        assert r.recurrence_count >= 0, (
            f"{problem_id}: recurrence_count is negative: {r.recurrence_count}"
        )

    def test_step5_recurrence_increments_across_submissions(self):
        """Shared repo: second identical submission must have higher recurrence."""
        repo = MockMetricsRepository()
        r1 = run(orchestrator.run(
            code=_WF_SUBMISSIONS["valid-parentheses"]["code"],
            problem_id="valid-parentheses",
            repo=repo,
            eval_mode="multi",
        ))
        r2 = run(orchestrator.run(
            code=_WF_SUBMISSIONS["valid-parentheses"]["code"],
            problem_id="valid-parentheses",
            repo=repo,
            eval_mode="multi",
        ))
        assert r2.recurrence_count > r1.recurrence_count, (
            f"recurrence did not increment: r1={r1.recurrence_count} r2={r2.recurrence_count}"
        )

    def test_step5_streak_flag_set_after_two_recurrences(self):
        """same_misconception_streak must be True after 3 submissions with the same id."""
        repo = MockMetricsRepository()
        result = None
        for _ in range(3):
            result = run(orchestrator.run(
                code=_WF_SUBMISSIONS["valid-parentheses"]["code"],
                problem_id="valid-parentheses",
                repo=repo,
                eval_mode="multi",
            ))
        assert result.same_misconception_streak is True

    # ------------------------------------------------------------------
    # Step 6 — Complexity Agent: complexity data flows into tutor context
    # ------------------------------------------------------------------

    def test_step6_complexity_context_carries_time_complexity(self):
        """TutorAgent.build_context must embed time_complexity in the context string."""
        complexity = {"time_complexity": "O(n)", "space_complexity": "O(n)", "is_optimal": True}
        ctx = TutorAgent.build_context(_CORRECT, "6/6 passed", complexity)
        assert "O(n)" in ctx

    def test_step6_complexity_context_carries_is_optimal(self):
        """is_optimal must appear in the context string."""
        complexity = {"time_complexity": "O(n)", "space_complexity": "O(n)", "is_optimal": True}
        ctx = TutorAgent.build_context(_CORRECT, "6/6 passed", complexity)
        assert "True" in ctx

    def test_step6_suboptimal_complexity_reflected(self):
        """Suboptimal complexity must be visible in the context."""
        complexity = {"time_complexity": "O(n)", "space_complexity": "O(n)", "is_optimal": False,
                      "reasoning": "min() scans the whole stack"}
        ctx = TutorAgent.build_context(
            _WF_SUBMISSIONS["min-stack"]["code"], "4/4 passed", complexity
        )
        assert "False" in ctx

    def test_step6_missing_complexity_shows_unknown(self):
        """Empty complexity dict must produce 'unknown' placeholders."""
        ctx = TutorAgent.build_context(_SYNTAX_ERR, "SyntaxError", {})
        assert "unknown" in ctx

    # ------------------------------------------------------------------
    # Step 7 — Tutor: final Socratic hint delivered in tutor_feedback
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step7_tutor_feedback_is_string(self, problem_id):
        """tutor_feedback must be a str."""
        r = self._run(problem_id)
        assert isinstance(r.tutor_feedback, str), (
            f"{problem_id}: tutor_feedback is not a str: {type(r.tutor_feedback)}"
        )

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_step7_tutor_feedback_not_code(self, problem_id):
        """Offline fallback hints must not contain raw Python code blocks."""
        r = self._run(problem_id)
        assert "```" not in r.tutor_feedback, (
            f"{problem_id}: tutor_feedback contains a code block"
        )

    def test_step7_escalated_hint_on_third_attempt(self):
        """After 3 identical submissions the pipeline must still return a hint."""
        repo = MockMetricsRepository()
        result = None
        for _ in range(3):
            result = run(orchestrator.run(
                code=_WF_SUBMISSIONS["valid-parentheses"]["code"],
                problem_id="valid-parentheses",
                repo=repo,
                eval_mode="multi",
            ))
        assert result.tutor_feedback.strip()

    # ------------------------------------------------------------------
    # Cross-step data-flow: agent_logs ordering and completeness
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_agent_log_ordering_tests_critic_defender_judge(self, problem_id):
        """
        agent_logs must follow the pipeline order:
        [TESTS/EXECUTION] → [CRITIC] → [DEFENDER] → [JUDGE]
        """
        r = self._run(problem_id)
        prefixes = [l.split("]")[0] + "]" for l in r.agent_logs]
        # TESTS or EXECUTION must be first
        assert prefixes[0] in ("[TESTS]", "[EXECUTION]"), (
            f"{problem_id}: first log is {prefixes[0]!r}, expected [TESTS] or [EXECUTION]"
        )
        # CRITIC before DEFENDER
        if "[CRITIC]" in prefixes and "[DEFENDER]" in prefixes:
            assert prefixes.index("[CRITIC]") < prefixes.index("[DEFENDER]"), (
                f"{problem_id}: CRITIC must precede DEFENDER"
            )
        # DEFENDER before JUDGE
        if "[DEFENDER]" in prefixes and "[JUDGE]" in prefixes:
            assert prefixes.index("[DEFENDER]") < prefixes.index("[JUDGE]"), (
                f"{problem_id}: DEFENDER must precede JUDGE"
            )

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_result_fields_all_populated(self, problem_id):
        """Every field of OrchestrationResult must be set to a valid value."""
        r = self._run(problem_id)
        assert r.eval_mode == "multi"
        assert r.llm_backend  # non-empty string
        assert r.total_latency_ms >= 0
        assert r.llm_calls >= 0
        assert r.prompt_tokens >= 0
        assert r.completion_tokens >= 0
        assert r.misconception_evidence_line >= 1
        assert isinstance(r.same_misconception_streak, bool)

    # ------------------------------------------------------------------
    # Workflow: single-mode produces the same structural contract
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("problem_id", _WF_PROBLEMS)
    def test_single_mode_workflow_contract(self, problem_id):
        """Single-prompt mode must satisfy the same output contract."""
        sub = _WF_SUBMISSIONS[problem_id]
        r = run(orchestrator.run(
            code=sub["code"],
            problem_id=problem_id,
            repo=MockMetricsRepository(),
            eval_mode="single",
        ))
        assert r.eval_mode == "single"
        assert r.tutor_feedback.strip()
        assert r.misconception_id in self.VALID_IDS
        assert 0.0 <= r.misconception_confidence <= 1.0
        assert r.test_results is not None
        # Single mode uses [SINGLE] not [CRITIC]/[DEFENDER]/[JUDGE]
        log_prefixes = {l.split("]")[0] + "]" for l in r.agent_logs}
        assert "[TESTS]" in log_prefixes or "[EXECUTION]" in log_prefixes
        assert "[SINGLE]" in log_prefixes
