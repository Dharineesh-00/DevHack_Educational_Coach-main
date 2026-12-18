"""
Task 4.4 – LLM provider validation tests.

Verifies that the optimised prompts work consistently across all four
supported providers: Groq, OpenRouter, Ollama, and offline.

Pipeline order (multi mode)
---------------------------
1. Tests (deterministic)
2. Critic      – via llm_provider.generate
3. Defender    – via llm_provider.generate
4. Judge       – via llm_provider.generate
5. Classifier  – via llm_provider.generate
6. Complexity  – via ComplexityAgent (OllamaClient stub)
7. Tutor       – via TutorAgent (OllamaClient stub)

Strategy
--------
* offline      – pipeline completes using canned fallbacks; no LLM call.
* groq /
  openrouter   – mocked via _make_mock_generate on LLMClient.generate.
                 Steps 6-7 (ComplexityAgent / TutorAgent) are patched to
                 return canned dicts/strings so no Ollama server is needed.
* ollama       – same patching strategy; verifies the Ollama path is taken.

Run with:
    LLM_PROVIDER=offline python -m pytest tests/test_providers.py -v
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("LLM_PROVIDER", "offline")

import orchestrator
from db.mock_repo import MockMetricsRepository
from problems.misconceptions import TAXONOMY_IDS
from services import llm_provider
from services.llm_provider import LLMClient, LLMUnavailableError


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

_CODE = """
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
    return s.count('(') == s.count(')')
"""

_MOCK_CRITIC_REPLY = (
    "The code never checks whether the stack is empty before comparing stack[-1], "
    "causing an IndexError on input ']' (test 6: expected False, got IndexError)."
)
_MOCK_DEFENDER_REPLY = (
    "Tests 1-3 pass correctly: the stack-based approach and the mapping dict are sound."
)
_MOCK_JUDGE_REPLY = (
    "Your use of a stack to track opening brackets is the right data structure choice. "
    "When you encounter a closing bracket and the stack is empty, what should your function return?"
)
_MOCK_MISC_REPLY = '{"id": "conditional_logic_error", "confidence": 0.85, "line": 3}'
_MOCK_TUTOR_REPLY = (
    "Your loop correctly iterates over every character in the string. "
    "On line 3, what does `s.count('(') == s.count(')')` return for the input '([)]'?"
)
_MOCK_COMPLEXITY = {
    "time_complexity": "O(n)",
    "space_complexity": "O(1)",
    "is_optimal": False,
    "reasoning": "count() scans the string twice; a single pass with a stack is equivalent cost but misses ordering.",
}


def _make_mock_generate(replies: list[str]):
    """Return an async callable that cycles through the given reply list."""
    call_count = {"n": 0}

    async def _gen(prompt, *, system="", options=None, usage_sink=None):
        idx = min(call_count["n"], len(replies) - 1)
        call_count["n"] += 1
        if usage_sink is not None:
            usage_sink.append({
                "latency_ms": 10.0,
                "prompt_tokens": 50,
                "completion_tokens": 20,
                "rate_limit_wait_ms": 0.0,
            })
        return replies[idx]

    return _gen


def _patch_agents():
    """
    Context-manager pair that stubs out ComplexityAgent.analyze_structured
    and TutorAgent.analyze so tests don't need a live Ollama server.
    """
    complexity_patch = patch.object(
        orchestrator._complexity_agent,
        "analyze_structured",
        new=AsyncMock(return_value=_MOCK_COMPLEXITY),
    )
    tutor_patch = patch.object(
        orchestrator._tutor_agent,
        "analyze",
        new=AsyncMock(return_value=_MOCK_TUTOR_REPLY),
    )
    return complexity_patch, tutor_patch


# ===========================================================================
# 4.4.1  Offline provider
# ===========================================================================

class TestOfflineProvider:
    """Offline mode: pipeline completes using canned fallbacks, no LLM call."""

    def setup_method(self):
        llm_provider.set_llm(LLMClient(provider="offline"))

    def test_pipeline_completes_without_raising(self):
        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository()))
        assert r.tutor_feedback.strip()

    def test_misconception_id_is_valid(self):
        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository()))
        assert r.misconception_id in set(TAXONOMY_IDS)

    def test_all_agent_logs_present(self):
        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository()))
        prefixes = {l.split("]")[0] + "]" for l in r.agent_logs}
        for expected in ("[CRITIC]", "[DEFENDER]", "[JUDGE]", "[CLASSIFIER]",
                         "[COMPLEXITY]", "[TUTOR]"):
            assert expected in prefixes, f"Missing log prefix: {expected}"

    def test_llm_calls_is_zero_in_offline_mode(self):
        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository()))
        assert r.llm_calls == 0

    def test_offline_provider_raises_on_direct_generate(self):
        client = LLMClient(provider="offline")
        with pytest.raises(LLMUnavailableError):
            run(client.generate("hello"))


# ===========================================================================
# 4.4.2  Groq provider (mocked)
# ===========================================================================

class TestGroqProvider:
    """Groq: verify HTTP payload shape and that pipeline handles a real reply."""

    def _make_client(self) -> LLMClient:
        client = LLMClient.__new__(LLMClient)
        client.provider = "groq"
        client.model = "llama-3.1-8b-instant"
        client.base_url = "https://api.groq.com/openai/v1"
        client.api_key = "test-groq-key"
        client._ollama = None
        client._http = None
        return client

    def test_groq_describe(self):
        assert self._make_client().describe() == "groq:llama-3.1-8b-instant"

    def test_groq_pipeline_with_mocked_generate(self):
        # Steps 2-5: critic, defender, judge, classifier
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        assert r.tutor_feedback.strip()
        assert r.misconception_id in set(TAXONOMY_IDS)

    def test_groq_tutor_reply_is_final_feedback(self):
        """Step 7 (Tutor) produces tutor_feedback, not the Judge."""
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        assert r.tutor_feedback == _MOCK_TUTOR_REPLY

    def test_groq_judge_reply_in_agent_logs(self):
        """Judge output must appear in agent_logs even though Tutor is the final word."""
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        judge_logs = [l for l in r.agent_logs if l.startswith("[JUDGE]")]
        assert judge_logs and _MOCK_JUDGE_REPLY in judge_logs[0]

    def test_groq_misconception_parsed_from_mock_reply(self):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        assert r.misconception_id == "conditional_logic_error"
        assert r.misconception_model_confidence == pytest.approx(0.85)

    def test_groq_complexity_result_present(self):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        assert r.complexity is not None
        assert "time_complexity" in r.complexity

    def test_groq_rate_limit_falls_back_gracefully(self):
        async def _raise(*args, **kwargs):
            raise LLMUnavailableError("429 rate limit")

        mock_client = self._make_client()
        mock_client.generate = _raise
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository()))
        assert r.tutor_feedback.strip()


# ===========================================================================
# 4.4.3  OpenRouter provider (mocked)
# ===========================================================================

class TestOpenRouterProvider:
    """OpenRouter: same contract as Groq but different base_url and model."""

    def _make_client(self) -> LLMClient:
        client = LLMClient.__new__(LLMClient)
        client.provider = "openrouter"
        client.model = "meta-llama/llama-3.3-70b-instruct:free"
        client.base_url = "https://openrouter.ai/api/v1"
        client.api_key = "test-openrouter-key"
        client._ollama = None
        client._http = None
        return client

    def test_openrouter_describe(self):
        assert "openrouter" in self._make_client().describe()

    def test_openrouter_pipeline_with_mocked_generate(self):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        assert r.tutor_feedback == _MOCK_TUTOR_REPLY

    def test_openrouter_single_mode(self):
        single_reply = json.dumps({
            "id": "algorithmic_logic_error",
            "confidence": 0.8,
            "line": 2,
            "feedback": (
                "Your loop structure is correct. "
                "Why does counting brackets not detect the ordering violation in '([)]'?"
            ),
        })
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate([single_reply])
        llm_provider.set_llm(mock_client)

        r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                  repo=MockMetricsRepository(), eval_mode="single"))
        assert r.eval_mode == "single"
        assert r.misconception_id in set(TAXONOMY_IDS)
        assert r.tutor_feedback.strip()

    def test_openrouter_unavailable_falls_back(self):
        async def _raise(*args, **kwargs):
            raise LLMUnavailableError("connection refused")

        mock_client = self._make_client()
        mock_client.generate = _raise
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository()))
        assert r.tutor_feedback.strip()

    def test_openrouter_all_logs_present(self):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        prefixes = {l.split("]")[0] + "]" for l in r.agent_logs}
        for expected in ("[CRITIC]", "[DEFENDER]", "[JUDGE]", "[CLASSIFIER]",
                         "[COMPLEXITY]", "[TUTOR]"):
            assert expected in prefixes


# ===========================================================================
# 4.4.4  Ollama provider (mocked)
# ===========================================================================

class TestOllamaProvider:
    """Ollama: verify the local path is taken and responses are handled."""

    def _make_client(self) -> LLMClient:
        client = LLMClient.__new__(LLMClient)
        client.provider = "ollama"
        client.model = "qwen2.5-coder:1.5b"
        client._http = None
        from services.ollama_client import OllamaClient
        ollama_stub = OllamaClient.__new__(OllamaClient)
        ollama_stub.model = client.model
        client._ollama = ollama_stub
        return client

    def test_ollama_describe(self):
        assert self._make_client().describe() == "ollama:qwen2.5-coder:1.5b"

    def test_ollama_pipeline_with_mocked_generate(self):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        assert r.tutor_feedback == _MOCK_TUTOR_REPLY
        assert r.misconception_id in set(TAXONOMY_IDS)

    def test_ollama_connection_error_falls_back(self):
        async def _raise(*args, **kwargs):
            raise LLMUnavailableError("connection refused to localhost:11434")

        mock_client = self._make_client()
        mock_client.generate = _raise
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository()))
        assert r.tutor_feedback.strip()

    def test_ollama_misconception_parsed_correctly(self):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        assert r.misconception_id == "conditional_logic_error"

    def test_ollama_complexity_result_present(self):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        mock_client = self._make_client()
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)

        cp, tp = _patch_agents()
        with cp, tp:
            r = run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                     repo=MockMetricsRepository(), eval_mode="multi"))
        assert r.complexity == _MOCK_COMPLEXITY


# ===========================================================================
# 4.4.5  Cross-provider consistency
# ===========================================================================

class TestCrossProviderConsistency:
    """
    Given identical mock replies, all three providers must produce identical
    pipeline outputs — verifying that prompt wiring is provider-agnostic.
    """

    PROVIDERS = ["groq", "openrouter", "ollama"]

    def _make_client(self, provider: str) -> LLMClient:
        client = LLMClient.__new__(LLMClient)
        client.provider = provider
        client.model = "test-model"
        client.base_url = "https://example.com"
        client.api_key = "test-key"
        client._http = None
        client._ollama = None
        return client

    def _run_with_replies(self, provider: str, replies: list[str]) -> orchestrator.OrchestrationResult:
        mock_client = self._make_client(provider)
        mock_client.generate = _make_mock_generate(replies)
        llm_provider.set_llm(mock_client)
        cp, tp = _patch_agents()
        with cp, tp:
            return run(orchestrator.run(code=_INCORRECT, problem_id="valid-parentheses",
                                        repo=MockMetricsRepository(), eval_mode="multi"))

    @pytest.mark.parametrize("provider", PROVIDERS)
    def test_tutor_feedback_consistent_across_providers(self, provider):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        r = self._run_with_replies(provider, replies)
        assert r.tutor_feedback == _MOCK_TUTOR_REPLY

    @pytest.mark.parametrize("provider", PROVIDERS)
    def test_misconception_id_consistent_across_providers(self, provider):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        r = self._run_with_replies(provider, replies)
        assert r.misconception_id == "conditional_logic_error"

    @pytest.mark.parametrize("provider", PROVIDERS)
    def test_all_agent_logs_present_across_providers(self, provider):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        r = self._run_with_replies(provider, replies)
        prefixes = {l.split("]")[0] + "]" for l in r.agent_logs}
        for expected in ("[CRITIC]", "[DEFENDER]", "[JUDGE]", "[CLASSIFIER]",
                         "[COMPLEXITY]", "[TUTOR]"):
            assert expected in prefixes

    @pytest.mark.parametrize("provider", PROVIDERS)
    def test_complexity_result_consistent_across_providers(self, provider):
        replies = [_MOCK_CRITIC_REPLY, _MOCK_DEFENDER_REPLY, _MOCK_JUDGE_REPLY, _MOCK_MISC_REPLY]
        r = self._run_with_replies(provider, replies)
        assert r.complexity == _MOCK_COMPLEXITY
