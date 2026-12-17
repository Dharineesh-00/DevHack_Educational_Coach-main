"""
Orchestrator — the 'Good Cop / Bad Cop Interview Panel' pipeline.

Pipeline (EVAL_MODE=multi, default)
-----------------------------------
1. Execute the code via deterministic test harness on Piston.
2. Produce structured test-result evidence (expected vs actual, pass/fail).
3. Critic and Defender run concurrently (asyncio.gather) on the same evidence.
4. Misconception classifier maps the Critic's review onto the closed taxonomy.
5. Judge reconciles both views and the learner history into a Socratic hint.

EVAL_MODE=single replaces steps 3-5 with one prompt (baseline for the paper).
The LLM backend is chosen with LLM_PROVIDER (groq | openrouter | ollama | offline).

Returns an :class:`OrchestrationResult` dataclass.
"""

from __future__ import annotations

import asyncio
import json as _json
import os
import re
import logging
import time
from collections import defaultdict
from dataclasses import dataclass

from db.base_repo import MetricsRepository
from db.mock_repo import MockMetricsRepository
from problems.definitions import get_problem
from problems.misconceptions import FALLBACK_ID, get_misconceptions
from services import llm_provider
from services.piston_runner import PistonClient
from services.test_runner import (
    TestResults,
    format_test_evidence,
    run_deterministic_tests,
)

logger = logging.getLogger(__name__)
_SEP = "=" * 60

# Simple in-memory failure tracker  { user_id: [timestamp, ...] }
_failure_log: dict[str, list[float]] = defaultdict(list)
_WINDOW = 300  # seconds (5 minutes)


def _record_failure(user_id: str) -> int:
    """Record a failed run and return how many failures in the last 5 min."""
    now = time.time()
    failures = _failure_log[user_id]
    failures.append(now)
    _failure_log[user_id] = [t for t in failures if now - t <= _WINDOW]
    return len(_failure_log[user_id])


def _vibe(failure_count: int) -> str:
    """Return a short frustration signal string for the VIBE log line."""
    if failure_count == 0:
        return "All good."
    if failure_count == 1:
        return "First failure. Stay calm, keep going."
    if failure_count <= 3:
        return f"Failed {failure_count} times in 5 min. Mild frustration."
    return f"Failed {failure_count} times in 5 min. High frustration."


# Shared singletons (instantiated once at import time)
_piston = PistonClient()

# Generation options for short, focused agent responses.
_FAST_OPTS: dict = {"max_tokens": 350, "temperature": 0.75}


@dataclass
class OrchestrationResult:
    """Holds every artefact produced by the debate pipeline."""

    # --- Piston execution ---
    language: str
    version: str
    stdout: str
    stderr: str
    execution_output: str  # combined stdout+stderr
    exit_code: int

    # --- Agent debate ---
    agent_logs: list[str]  # list[str]: one formatted line per panel member
    tutor_feedback: str    # Judge's final Socratic response

    # --- Misconception pipeline ---
    misconception_id: str
    misconception_confidence: float
    misconception_evidence_line: int
    recurrence_count: int
    same_misconception_streak: bool

    # --- Real test execution results ---
    test_results: TestResults | None = None

    # --- Confidence breakdown (C = 0.4M + 0.3S + 0.3E) ---
    misconception_model_confidence: float = 0.0
    confidence_band: str = ""

    # --- Cost / provenance (for evaluation) ---
    eval_mode: str = "multi"
    llm_backend: str = ""
    llm_latency_ms: float = 0.0
    rate_limit_wait_ms: float = 0.0
    total_latency_ms: float = 0.0
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


def _eval_mode(explicit: str | None) -> str:
    mode = (explicit or os.getenv("EVAL_MODE", "multi")).strip().lower()
    return "single" if mode in ("single", "single-prompt", "single_prompt") else "multi"


async def _safe_generate(
    prompt: str,
    options: dict | None = None,
    fallback: str = "",
    usage_sink: list | None = None,
    system: str = "",
) -> str:
    """Generate an LLM response; return ``fallback`` if the provider is unavailable."""
    try:
        reply = await llm_provider.get_llm().generate(
            prompt, system=system, options=options or _FAST_OPTS, usage_sink=usage_sink
        )
        clean = (reply or "").strip()
        return clean if clean else fallback
    except Exception as exc:  # provider down, bad key, rate limit, offline mode ...
        logger.warning("[orchestrator] LLM generation failed, using fallback: %s", exc)
        return fallback


def _parse_misconception(raw: str, allowed_ids: set[str]) -> tuple[str, float, int | None]:
    """Extract {"id", "confidence", "line"} from a model reply, tolerating extra text."""
    match = re.search(r"\{.*?\}", raw or "", re.DOTALL)
    if match:
        try:
            data = _json.loads(match.group(0))
            mid = str(data.get("id") or data.get("misconception_id") or "").strip()
            if mid in allowed_ids:
                try:
                    line = int(data.get("line"))
                except (TypeError, ValueError):
                    line = None
                return mid, max(0.0, min(1.0, float(data.get("confidence", 0.5)))), line
        except (ValueError, TypeError):
            pass
    # Last resort: a bare taxonomy id somewhere in the text.
    for mid in allowed_ids:
        if mid != FALLBACK_ID and mid in (raw or ""):
            return mid, 0.5, None
    return FALLBACK_ID, 0.5, None


def _first_code_line(code: str) -> int:
    return next(
        (i + 1 for i, ln in enumerate(code.splitlines()) if ln.strip() and not ln.strip().startswith("#")),
        1,
    )


def weighted_confidence(
    match_score: float, line: int | None, code: str, test_results: TestResults | None
) -> tuple[float, int, str]:
    """Paper Section IV-C: C = 0.4*M + 0.3*S + 0.3*E.

    M  match between the faulty construct and the category (the model's own score, 0-1)
    S  source-line evidence: 1.0 if the model named a real, non-blank line, else 0.0
    E  execution evidence: 1.0 if a test failed or the code raised, 0.5 if every test
       passed (complexity flaws are not visible in test output), 0.0 without tests

    Returns (C, evidence_line, band) with band high (>=0.80), moderate (>=0.60) or low.
    """
    lines = code.splitlines()
    valid_line = line is not None and 1 <= line <= len(lines) and bool(lines[line - 1].strip())
    s = 1.0 if valid_line else 0.0
    if test_results is None:
        e = 0.0
    elif test_results.status == "passed":
        e = 0.5
    else:
        e = 1.0
    c = round(0.4 * max(0.0, min(1.0, match_score)) + 0.3 * s + 0.3 * e, 2)
    band = "high" if c >= 0.80 else "moderate" if c >= 0.60 else "low"
    return c, (line if valid_line else _first_code_line(code)), band


async def run(
    code: str,
    language: str = "python",
    user_id: str = "anonymous",
    problem_id: str = "valid-parentheses",
    repo: MetricsRepository | None = None,
    eval_mode: str | None = None,
) -> OrchestrationResult:
    """Execute the full DSA analysis pipeline for a submitted code snippet."""
    if repo is None:
        repo = MockMetricsRepository()
    mode = _eval_mode(eval_mode)
    t_start = time.perf_counter()
    usage: list[dict] = []

    # ------------------------------------------------------------------
    # Step 1 — Deterministic Test Execution via Piston
    # ------------------------------------------------------------------
    problem = get_problem(problem_id)
    test_results: TestResults | None = None

    if problem is not None:
        test_results = await run_deterministic_tests(
            piston_client=_piston,
            problem=problem,
            code=code,
            language=language,
        )
        exec_language = language
        exec_version = "3.10.0"
        stdout = test_results.execution.stdout
        stderr = test_results.execution.stderr
        exit_code = test_results.execution.exit_code
        execution_output = (stderr.strip() or stdout.strip() or "")
    else:
        piston_response = await _piston.execute_code(language=language, code=code)
        run_data = piston_response.get("run", {})
        exec_language = piston_response.get("language", language)
        exec_version = piston_response.get("version", "unknown")
        stdout = run_data.get("stdout", "")
        stderr = run_data.get("stderr", "")
        execution_output = run_data.get("output", "")
        exit_code = run_data.get("code", -1)

    logger.info(
        "\n%s\n[EXECUTION] exit_code=%d language=%s version=%s\n stdout: %s\n stderr: %s\n%s",
        _SEP, exit_code, exec_language, exec_version,
        stdout.strip() or "(none)", stderr.strip() or "(none)", _SEP,
    )

    is_failed = (test_results.status != "passed") if test_results else (exit_code != 0)
    failure_count = _record_failure(user_id) if is_failed else 0
    logger.info("[AGENT: VIBE]  user_id=%s  |  %s", user_id, _vibe(failure_count))

    problem_title = problem.title if problem else problem_id
    offline_hint = problem.offline_hint if problem else (
        "What must stay true after each step of your loop, and which edge case breaks it?"
    )
    if test_results:
        evidence_str = format_test_evidence(test_results)
    else:
        evidence_str = f"Execution output: {execution_output}\nExit code: {exit_code}"
    passed_info = (
        f"{test_results.summary.passed}/{test_results.summary.total} tests passed."
        if test_results else ""
    )

    allowed_misconceptions = get_misconceptions(problem_id)
    allowed_ids = {item["id"] for item in allowed_misconceptions}
    misconception_options = "\n".join(
        f'- {item["id"]}: {item["description"]}' for item in allowed_misconceptions
    )

    # Previous history for this learner is needed by the Judge / single prompt.
    # It is read after classification (record_misconception returns the count).

    # Canned fallbacks (used only when the LLM is unreachable)
    if test_results and test_results.status == "passed":
        critic_fallback = "All deterministic tests pass; now justify the time and space complexity of your approach."
        judge_fallback = "Great work getting every test to pass! What is the worst-case time and space cost of your solution, and could either be reduced?"
    elif test_results and test_results.reason in ("syntax_error", "runtime_error", "timeout"):
        critic_fallback = f"The code failed with a {test_results.reason.replace('_', ' ')}; it never reached the logic under test."
        judge_fallback = f"Let's first get the code running: re-read the error message. {offline_hint}"
    elif test_results:
        critic_fallback = f"The code failed {test_results.summary.failed} of {test_results.summary.total} test cases."
        judge_fallback = f"You are on the right track. {offline_hint}"
    else:
        critic_fallback = "The implementation mishandles at least one edge case."
        judge_fallback = offline_hint
    defender_fallback = "The overall structure is a reasonable starting point; the remaining issue is localized."

    critic_review = defender_review = ""

    if mode == "multi":
        # --------------------------------------------------------------
        # Step 2 — Critic and Defender run concurrently on the evidence
        # --------------------------------------------------------------
        critic_prompt = (
            f"You are a ruthless Staff Engineer interviewing a candidate for '{problem_title}'.\n"
            f"Candidate code:\n{code}\n\n"
            f"DETERMINISTIC TEST EVIDENCE:\n{evidence_str}\n\n"
            f"Instructions:\n"
            f"The test runner has ALREADY tested the code. Do not re-evaluate whether tests passed.\n"
            f"In exactly 1 or 2 short sentences, name the precise algorithmic flaw, logic bug, "
            f"or complexity problem shown by the evidence. Be harsh but technically accurate. Do not offer code."
        )
        defender_prompt = (
            f"You are an empathetic coach reviewing a student's attempt at '{problem_title}'.\n"
            f"{passed_info}\n"
            f"DETERMINISTIC TEST EVIDENCE:\n{evidence_str}\n\n"
            f"Student code:\n{code}\n\n"
            f"In exactly 1 or 2 short sentences, point out what the student got right "
            f"(approach, data-structure choice, handled cases, naming). Be specific and honest. Do not offer code."
        )
        logger.info("[AGENT: CRITIC || DEFENDER] running in parallel via %s", llm_provider.get_llm().describe())
        critic_review, defender_review = await asyncio.gather(
            _safe_generate(critic_prompt, _FAST_OPTS, critic_fallback, usage),
            _safe_generate(defender_prompt, _FAST_OPTS, defender_fallback, usage),
        )
        logger.info("\n[CRITIC]\n%s\n[DEFENDER]\n%s\n%s", critic_review, defender_review, _SEP)

        # --------------------------------------------------------------
        # Step 3 — Misconception classification (closed taxonomy)
        # --------------------------------------------------------------
        misconception_prompt = (
            f"Problem: {problem_title}\n"
            f"Student code:\n{code}\n\n"
            f"Test evidence:\n{evidence_str}\n\n"
            f"Code review: \"{critic_review}\"\n\n"
            f"Choose exactly ONE misconception category from this allowed list:\n"
            f"{misconception_options}\n"
            f"Respond with ONLY valid JSON (no markdown) in this exact shape: "
            f'{{"id": "<one allowed id>", "confidence": <0.0-1.0>, "line": <1-based line number of the faulty code>}}. '
            f"Do not invent a new id. No other text."
        )
        raw_misc = await _safe_generate(
            misconception_prompt,
            {"max_tokens": 100, "temperature": 0.0},
            f'{{"id": "{FALLBACK_ID}", "confidence": 0.5}}',
            usage,
        )
        logger.info("[MISCONCEPTION RAW] %r", raw_misc)
        misconception_id, model_confidence, model_line = _parse_misconception(raw_misc, allowed_ids)
        misconception_confidence, evidence_line, confidence_band = weighted_confidence(
            model_confidence, model_line, code, test_results
        )
        recurrence_count = await repo.record_misconception(
            user_id=user_id,
            misconception_id=misconception_id,
            confidence=misconception_confidence,
        )

        # --------------------------------------------------------------
        # Step 4 — Judge (Socratic synthesis with learner history)
        # --------------------------------------------------------------
        escalation_instruction = (
            "The misconception has recurred at least twice, so escalate specificity: "
            "name the repeated pattern and ask a targeted Socratic question."
            if recurrence_count >= 2
            else "Use a general Socratic question that helps the student resolve the flaw."
        )
        judge_prompt = (
            f"You are the Lead Interviewer.\n"
            f"Problem: {problem_title}\n"
            f"{passed_info}\n"
            f"The Critic said: \"{critic_review}\".\n"
            f"The Defender said: \"{defender_review}\".\n"
            f"Detected misconception: {misconception_id} (confidence {misconception_confidence:.2f}).\n"
            f"Prior occurrences of this misconception: {recurrence_count}.\n"
            f"{escalation_instruction}\n\n"
            f"Synthesize this debate. Write a friendly, 2-sentence response to the student.\n"
            f"Acknowledge the good (from the Defender), but push them to resolve the flaw using a "
            f"Socratic question. NEVER write code for them."
        )
        final_response = await _safe_generate(judge_prompt, _FAST_OPTS, judge_fallback, usage)
        logger.info("\n[JUDGE]\n%s\n%s", final_response, _SEP)
    else:
        # --------------------------------------------------------------
        # Single-prompt baseline: one call does assessment + label + hint
        # --------------------------------------------------------------
        single_prompt = (
            f"You are a DSA tutor evaluating a student's attempt at '{problem_title}'.\n"
            f"Student code:\n{code}\n\n"
            f"DETERMINISTIC TEST EVIDENCE:\n{evidence_str}\n\n"
            f"Allowed misconception categories:\n{misconception_options}\n\n"
            f"Respond with ONLY valid JSON (no markdown) in this exact shape: "
            f'{{"id": "<one allowed id>", "confidence": <0.0-1.0>, '
            f'"line": <1-based line number of the faulty code>, '
            f'"feedback": "<2-sentence Socratic hint, no code>"}}'
        )
        raw = await _safe_generate(
            single_prompt,
            {"max_tokens": 300, "temperature": 0.0},
            _json.dumps({"id": FALLBACK_ID, "confidence": 0.5, "feedback": judge_fallback}),
            usage,
        )
        misconception_id, model_confidence, model_line = _parse_misconception(raw, allowed_ids)
        misconception_confidence, evidence_line, confidence_band = weighted_confidence(
            model_confidence, model_line, code, test_results
        )
        try:
            final_response = str(_json.loads(re.search(r"\{.*\}", raw, re.DOTALL).group(0)).get("feedback") or judge_fallback)
        except Exception:
            final_response = judge_fallback
        recurrence_count = await repo.record_misconception(
            user_id=user_id,
            misconception_id=misconception_id,
            confidence=misconception_confidence,
        )

    same_misconception_streak = recurrence_count >= 2

    # ------------------------------------------------------------------
    # Step 5 — Assemble agent logs + persist mastery signal
    # ------------------------------------------------------------------
    test_line = (
        f"[TESTS] {test_results.summary.passed}/{test_results.summary.total} passed ({test_results.reason})"
        if test_results
        else f"[EXECUTION] Exit code {exit_code}"
    )
    if mode == "multi":
        agent_logs = [
            test_line,
            f"[CRITIC] {critic_review}",
            f"[DEFENDER] {defender_review}",
            f"[JUDGE] {final_response}",
        ]
    else:
        agent_logs = [test_line, f"[SINGLE] {final_response}"]

    await repo.update_user_mastery(
        user_id=user_id,
        concept=misconception_id,
        score=50 if is_failed else 100,
    )

    total_ms = (time.perf_counter() - t_start) * 1000
    return OrchestrationResult(
        language=exec_language,
        version=exec_version,
        stdout=stdout,
        stderr=stderr,
        execution_output=execution_output,
        exit_code=exit_code,
        agent_logs=agent_logs,
        tutor_feedback=final_response,
        misconception_id=misconception_id,
        misconception_confidence=misconception_confidence,
        misconception_evidence_line=evidence_line,
        recurrence_count=recurrence_count,
        same_misconception_streak=same_misconception_streak,
        misconception_model_confidence=model_confidence,
        confidence_band=confidence_band,
        test_results=test_results,
        eval_mode=mode,
        llm_backend=llm_provider.get_llm().describe(),
        llm_latency_ms=round(sum(u["latency_ms"] for u in usage), 1),
        rate_limit_wait_ms=round(sum(u.get("rate_limit_wait_ms", 0.0) for u in usage), 1),
        total_latency_ms=round(total_ms, 1),
        llm_calls=len(usage),
        prompt_tokens=sum(u["prompt_tokens"] for u in usage),
        completion_tokens=sum(u["completion_tokens"] for u in usage),
    )
