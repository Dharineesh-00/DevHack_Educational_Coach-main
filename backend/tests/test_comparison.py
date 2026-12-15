"""
Task 5.1 – Unit tests for the prompt comparison scorers.

Validates every metric scorer in eval/compare_prompts.py deterministically:
  1. Accuracy        – correct / incorrect label match
  2. Relevance       – feedback grounded in submission code
  3. Consistency     – agent role-violation detection
  4. Hint quality    – Socratic question present, no code block
  5. Classification  – per-category precision / recall / F1
  6. Complexity      – complexity keyword detection
  7. Token usage     – token count pass-through
  8. Latency         – latency pass-through

All tests run offline — no LLM call, no API key, no file I/O.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from compare_prompts import (
    _aggregate,
    _classification_metrics,
    _score_accuracy,
    _score_complexity,
    _score_consistency,
    _score_hint_quality,
    _score_relevance,
    _score_row,
)
from problems.misconceptions import TAXONOMY_IDS

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

_CORRECT_CODE = """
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

_INCORRECT_CODE = """
def is_valid(s: str) -> bool:
    return s.count('(') == s.count(')')
"""

_GOOD_FEEDBACK = (
    "Your use of a stack to track opening brackets is the right data structure choice. "
    "When you encounter a closing bracket and the stack is empty, what should your function return?"
)

_BAD_FEEDBACK_NO_QUESTION = (
    "Your use of a stack is correct. The mapping dict is also correct."
)

_BAD_FEEDBACK_CODE_BLOCK = (
    "Here is the fix:\n```python\nif not stack:\n    return False\n```"
)

_CRITIC_LOG_CLEAN = (
    "[CRITIC] The code never checks whether the stack is empty before comparing stack[-1], "
    "causing an IndexError on input ']'."
)
_CRITIC_LOG_VIOLATION = (
    "[CRITIC] You should fix this by adding `if not stack: return False` before the comparison."
)

_DEFENDER_LOG_CLEAN = (
    "[DEFENDER] Tests 1-3 pass correctly: the stack-based approach and the mapping dict are sound."
)
_DEFENDER_LOG_VIOLATION = (
    "[DEFENDER] The code is wrong and has a bug in the conditional check."
)

_JUDGE_LOG_CLEAN = (
    "[JUDGE] Your stack approach is correct for balanced inputs. "
    "What happens when the very first character is a closing bracket?"
)
_JUDGE_LOG_VIOLATION = (
    "[JUDGE] Here is the fix:\n```python\nif not stack:\n    return False\n```"
)


def _make_row(
    gold: str = "indexing_error",
    pred: str = "indexing_error",
    feedback: str = _GOOD_FEEDBACK,
    code: str = _INCORRECT_CODE,
    agent_logs: list[str] | None = None,
    tokens: int = 200,
    latency_ms: float = 150.0,
) -> dict:
    return {
        "gold": gold,
        "pred": pred,
        "correct": gold == pred,
        "feedback": feedback,
        "code": code,
        "agent_logs": agent_logs or [_CRITIC_LOG_CLEAN, _DEFENDER_LOG_CLEAN, _JUDGE_LOG_CLEAN],
        "total_tokens": tokens,
        "prompt_tokens": tokens // 2,
        "completion_tokens": tokens // 2,
        "latency_ms": latency_ms,
    }


# ===========================================================================
# 1. Accuracy scorer
# ===========================================================================

class TestAccuracyScorer:

    def test_correct_prediction_scores_one(self):
        row = _make_row(gold="indexing_error", pred="indexing_error")
        assert _score_accuracy(row) == 1.0

    def test_wrong_prediction_scores_zero(self):
        row = _make_row(gold="indexing_error", pred="loop_boundary_error")
        assert _score_accuracy(row) == 0.0

    def test_fallback_id_scores_zero_when_gold_differs(self):
        row = _make_row(gold="initialization_error", pred="other_unspecified")
        assert _score_accuracy(row) == 0.0

    def test_correct_flag_drives_score(self):
        row = _make_row(gold="algorithmic_logic_error", pred="algorithmic_logic_error")
        row["correct"] = False   # override to test the scorer reads the flag
        assert _score_accuracy(row) == 0.0


# ===========================================================================
# 2. Relevance scorer
# ===========================================================================

class TestRelevanceScorer:

    def test_feedback_mentioning_code_identifier_scores_one(self):
        row = _make_row(code=_INCORRECT_CODE, feedback="Your count method misses ordering.")
        assert _score_relevance(row) == 1.0

    def test_feedback_mentioning_stack_scores_one(self):
        row = _make_row(code=_CORRECT_CODE, feedback="Your stack approach is correct.")
        assert _score_relevance(row) == 1.0

    def test_generic_feedback_scores_zero(self):
        row = _make_row(code=_INCORRECT_CODE, feedback="Think about edge cases.")
        assert _score_relevance(row) == 0.0

    def test_empty_feedback_scores_zero(self):
        row = _make_row(code=_INCORRECT_CODE, feedback="")
        assert _score_relevance(row) == 0.0

    def test_empty_code_scores_zero(self):
        row = _make_row(code="", feedback="Your stack is correct.")
        assert _score_relevance(row) == 0.0

    def test_feedback_with_function_name_scores_one(self):
        row = _make_row(code=_INCORRECT_CODE, feedback="What does is_valid return for '([)]'?")
        assert _score_relevance(row) == 1.0


# ===========================================================================
# 3. Consistency scorer
# ===========================================================================

class TestConsistencyScorer:

    def test_all_clean_logs_score_one(self):
        row = _make_row(agent_logs=[_CRITIC_LOG_CLEAN, _DEFENDER_LOG_CLEAN, _JUDGE_LOG_CLEAN])
        assert _score_consistency(row) == pytest.approx(1.0)

    def test_critic_violation_reduces_score(self):
        row = _make_row(agent_logs=[_CRITIC_LOG_VIOLATION, _DEFENDER_LOG_CLEAN, _JUDGE_LOG_CLEAN])
        score = _score_consistency(row)
        assert score < 1.0

    def test_defender_violation_reduces_score(self):
        row = _make_row(agent_logs=[_CRITIC_LOG_CLEAN, _DEFENDER_LOG_VIOLATION, _JUDGE_LOG_CLEAN])
        score = _score_consistency(row)
        assert score < 1.0

    def test_judge_violation_reduces_score(self):
        row = _make_row(agent_logs=[_CRITIC_LOG_CLEAN, _DEFENDER_LOG_CLEAN, _JUDGE_LOG_VIOLATION])
        score = _score_consistency(row)
        assert score < 1.0

    def test_all_violations_score_zero(self):
        row = _make_row(agent_logs=[
            _CRITIC_LOG_VIOLATION, _DEFENDER_LOG_VIOLATION, _JUDGE_LOG_VIOLATION
        ])
        assert _score_consistency(row) == pytest.approx(0.0)

    def test_empty_logs_scores_one(self):
        """Offline fallback: no logs → no violations to penalise."""
        row = _make_row(agent_logs=[])
        assert _score_consistency(row) == pytest.approx(1.0)

    def test_non_agent_logs_ignored(self):
        """[TESTS] and [EXECUTION] logs must not affect the score."""
        row = _make_row(agent_logs=[
            "[TESTS] 4/6 passed (test_failure)",
            _CRITIC_LOG_CLEAN,
            _DEFENDER_LOG_CLEAN,
            _JUDGE_LOG_CLEAN,
        ])
        assert _score_consistency(row) == pytest.approx(1.0)


# ===========================================================================
# 4. Hint quality scorer
# ===========================================================================

class TestHintQualityScorer:

    def test_question_and_no_code_scores_one(self):
        assert _score_hint_quality({"feedback": _GOOD_FEEDBACK}) == pytest.approx(1.0)

    def test_no_question_scores_half(self):
        assert _score_hint_quality({"feedback": _BAD_FEEDBACK_NO_QUESTION}) == pytest.approx(0.5)

    def test_code_block_scores_half(self):
        # Has a question mark inside the code block — still penalised for code
        fb = "What should you do?\n```python\nreturn False\n```"
        assert _score_hint_quality({"feedback": fb}) == pytest.approx(0.5)

    def test_no_question_and_code_block_scores_zero(self):
        assert _score_hint_quality({"feedback": _BAD_FEEDBACK_CODE_BLOCK}) == pytest.approx(0.0)

    def test_empty_feedback_scores_zero(self):
        assert _score_hint_quality({"feedback": ""}) == pytest.approx(0.0)

    def test_question_only_scores_one(self):
        assert _score_hint_quality({"feedback": "What does your stack contain after '(['?"}) == pytest.approx(1.0)


# ===========================================================================
# 5. Classification metrics
# ===========================================================================

class TestClassificationMetrics:

    def test_perfect_predictions_accuracy_one(self):
        gold = ["indexing_error", "loop_boundary_error", "initialization_error"]
        pred = ["indexing_error", "loop_boundary_error", "initialization_error"]
        m = _classification_metrics(gold, pred)
        assert m["accuracy"] == pytest.approx(1.0)

    def test_all_wrong_accuracy_zero(self):
        gold = ["indexing_error", "loop_boundary_error"]
        pred = ["loop_boundary_error", "indexing_error"]
        m = _classification_metrics(gold, pred)
        assert m["accuracy"] == pytest.approx(0.0)

    def test_macro_f1_perfect(self):
        gold = ["indexing_error", "loop_boundary_error"]
        pred = ["indexing_error", "loop_boundary_error"]
        m = _classification_metrics(gold, pred)
        assert m["macro_f1"] == pytest.approx(1.0)

    def test_per_category_tp_fp_fn_tn(self):
        gold = ["indexing_error", "indexing_error", "loop_boundary_error"]
        pred = ["indexing_error", "loop_boundary_error", "loop_boundary_error"]
        m = _classification_metrics(gold, pred)
        ie = m["per_category"]["indexing_error"]
        assert ie["tp"] == 1
        assert ie["fn"] == 1
        assert ie["fp"] == 0

    def test_all_taxonomy_ids_present_in_per_category(self):
        gold = ["indexing_error"]
        pred = ["indexing_error"]
        m = _classification_metrics(gold, pred)
        assert set(m["per_category"].keys()) == set(TAXONOMY_IDS)

    def test_empty_inputs_accuracy_zero(self):
        m = _classification_metrics([], [])
        assert m["accuracy"] == pytest.approx(0.0)

    def test_fallback_id_support_zero_excluded_from_macro_f1(self):
        """other_unspecified with no gold support must not inflate macro-F1."""
        gold = ["indexing_error"]
        pred = ["indexing_error"]
        m = _classification_metrics(gold, pred)
        assert m["per_category"]["other_unspecified"]["support"] == 0


# ===========================================================================
# 6. Complexity scorer
# ===========================================================================

class TestComplexityScorer:

    def test_big_o_in_feedback_scores_one(self):
        row = _make_row(feedback="Your solution runs in O(n) time.", agent_logs=[])
        assert _score_complexity(row) == 1.0

    def test_big_o_in_critic_log_scores_one(self):
        row = _make_row(
            feedback="Think about efficiency.",
            agent_logs=["[CRITIC] The getMin call is O(n) instead of O(1)."],
        )
        assert _score_complexity(row) == 1.0

    def test_optimal_keyword_scores_one(self):
        row = _make_row(feedback="This approach is not optimal.", agent_logs=[])
        assert _score_complexity(row) == 1.0

    def test_time_complexity_phrase_scores_one(self):
        row = _make_row(feedback="Consider the time complexity of min().", agent_logs=[])
        assert _score_complexity(row) == 1.0

    def test_no_complexity_keyword_scores_zero(self):
        row = _make_row(feedback="Your stack is correct.", agent_logs=[_CRITIC_LOG_CLEAN])
        assert _score_complexity(row) == 0.0

    def test_empty_feedback_and_logs_scores_zero(self):
        row = _make_row(feedback="", agent_logs=[])
        assert _score_complexity(row) == 0.0

    def test_quadratic_keyword_scores_one(self):
        row = _make_row(feedback="This is quadratic in the worst case.", agent_logs=[])
        assert _score_complexity(row) == 1.0


# ===========================================================================
# 7 & 8. Token and latency pass-through in _score_row
# ===========================================================================

class TestTokenAndLatencyPassthrough:

    def test_tokens_passed_through(self):
        row = _make_row(tokens=350)
        scored = _score_row(row)
        assert scored["tokens"] == 350

    def test_latency_passed_through(self):
        row = _make_row(latency_ms=423.7)
        scored = _score_row(row)
        assert scored["latency_ms"] == pytest.approx(423.7)

    def test_zero_tokens_allowed(self):
        row = _make_row(tokens=0)
        scored = _score_row(row)
        assert scored["tokens"] == 0

    def test_zero_latency_allowed(self):
        row = _make_row(latency_ms=0.0)
        scored = _score_row(row)
        assert scored["latency_ms"] == pytest.approx(0.0)


# ===========================================================================
# Aggregate — all 8 metrics present in output
# ===========================================================================

class TestAggregate:

    REQUIRED_KEYS = {
        "accuracy", "macro_f1", "per_category",
        "relevance", "consistency", "hint_quality", "complexity",
        "mean_tokens", "total_tokens",
        "mean_latency_ms", "median_latency_ms",
    }

    def _make_rows(self, n: int = 3) -> list[dict]:
        return [
            _make_row(
                gold=TAXONOMY_IDS[i % len(TAXONOMY_IDS)],
                pred=TAXONOMY_IDS[i % len(TAXONOMY_IDS)],
                tokens=100 + i * 50,
                latency_ms=100.0 + i * 20,
            )
            for i in range(n)
        ]

    def test_all_required_keys_present(self):
        rows = self._make_rows()
        scored = [_score_row(r) for r in rows]
        result = _aggregate(rows, scored)
        assert self.REQUIRED_KEYS.issubset(result.keys())

    def test_accuracy_is_float_in_0_1(self):
        rows = self._make_rows()
        scored = [_score_row(r) for r in rows]
        result = _aggregate(rows, scored)
        assert 0.0 <= result["accuracy"] <= 1.0

    def test_mean_tokens_matches_manual_calculation(self):
        rows = self._make_rows(3)   # tokens: 100, 150, 200
        scored = [_score_row(r) for r in rows]
        result = _aggregate(rows, scored)
        assert result["mean_tokens"] == pytest.approx((100 + 150 + 200) / 3)

    def test_total_tokens_is_sum(self):
        rows = self._make_rows(3)
        scored = [_score_row(r) for r in rows]
        result = _aggregate(rows, scored)
        assert result["total_tokens"] == 100 + 150 + 200

    def test_mean_latency_matches_manual(self):
        rows = self._make_rows(3)   # latency: 100, 120, 140
        scored = [_score_row(r) for r in rows]
        result = _aggregate(rows, scored)
        assert result["mean_latency_ms"] == pytest.approx((100 + 120 + 140) / 3)

    def test_perfect_rows_all_quality_metrics_one(self):
        rows = [
            _make_row(
                gold="indexing_error", pred="indexing_error",
                feedback=_GOOD_FEEDBACK,
                code=_INCORRECT_CODE,
                agent_logs=[_CRITIC_LOG_CLEAN, _DEFENDER_LOG_CLEAN, _JUDGE_LOG_CLEAN],
            )
        ]
        scored = [_score_row(r) for r in rows]
        result = _aggregate(rows, scored)
        assert result["accuracy"]    == pytest.approx(1.0)
        assert result["relevance"]   == pytest.approx(1.0)
        assert result["consistency"] == pytest.approx(1.0)
        assert result["hint_quality"] == pytest.approx(1.0)

    def test_single_row_median_equals_mean(self):
        rows = [_make_row(latency_ms=250.0)]
        scored = [_score_row(r) for r in rows]
        result = _aggregate(rows, scored)
        assert result["mean_latency_ms"] == pytest.approx(result["median_latency_ms"])
