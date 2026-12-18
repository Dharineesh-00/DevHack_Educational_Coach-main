"""
Orchestrator — the 'Good Cop / Bad Cop Interview Panel' pipeline.

Pipeline (EVAL_MODE=multi, default)
-----------------------------------
1. Execute the code via deterministic test harness on Piston.
2. Critic analyses test evidence and identifies the root cause.
3. Defender highlights genuine strengths from passing tests.
4. Judge reconciles both arguments into a 2-sentence Socratic hint.
5. Misconception Classifier maps the Critic's finding onto the closed taxonomy.
6. Complexity Agent analyses time/space efficiency.
7. Tutor delivers the final Socratic guidance to the student.

EVAL_MODE=single replaces steps 2-7 with one prompt (baseline for the paper).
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

from agents.complexity_agent import ComplexityAgent
from agents.tutor_agent import TutorAgent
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

_complexity_agent = ComplexityAgent()
_tutor_agent = TutorAgent()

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
# Critic gets extra room: structured per-cause triples can exceed 350 tokens
# on submissions with multiple distinct root causes.
_CRITIC_OPTS: dict = {"max_tokens": 400, "temperature": 0.75}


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
    tutor_feedback: str    # Tutor's final Socratic response

    # --- Misconception pipeline ---
    misconception_id: str
    misconception_confidence: float
    misconception_evidence_line: int
    recurrence_count: int
    same_misconception_streak: bool

    # --- Real test execution results ---
    test_results: TestResults | None = None

    # --- Complexity analysis ---
    complexity: dict | None = None

    # --- Cost / provenance (for evaluation) ---
    eval_mode: str = "multi"
    llm_backend: str = ""
    llm_latency_ms: float = 0.0
    rate_limit_wait_ms: float = 0.0
    # Wall time per stage in ms: tests, critic, defender, classifier, judge (multi)
    # or tests, single (single-prompt). Rate-limit waits are excluded.
    agent_timings_ms: dict | None = None
    # Confidence breakdown (C = 0.4M + 0.3S + 0.3E)
    misconception_model_confidence: float = 0.0
    confidence_band: str = ""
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
    agent: str = "",
    timings: dict | None = None,
) -> str:
    """Generate an LLM response; return ``fallback`` if the provider is unavailable.

    When ``agent`` and ``timings`` are given, the agent's wall time in ms (minus any
    provider rate-limit waits) is stored in ``timings[agent]`` and each usage record
    is tagged with the agent name.
    """
    calls: list[dict] = []
    t0 = time.perf_counter()
    try:
        reply = await llm_provider.get_llm().generate(
            prompt, system=system, options=options or _FAST_OPTS, usage_sink=calls
        )
        clean = (reply or "").strip()
        result = clean if clean else fallback
    except Exception as exc:  # provider down, bad key, rate limit, offline mode ...
        logger.warning("[orchestrator] LLM generation failed, using fallback: %s", exc)
        result = fallback
    elapsed = (time.perf_counter() - t0) * 1000 - sum(c.get("rate_limit_wait_ms", 0.0) for c in calls)
    for c in calls:
        c["agent"] = agent
    if usage_sink is not None:
        usage_sink.extend(calls)
    if timings is not None and agent:
        timings[agent] = round(elapsed, 1)
    return result


def _parse_misconception(raw: str, allowed_ids: set[str]) -> tuple[str, float]:
    """Extract (id, confidence) from a model reply, tolerating extra text."""
    mid, conf, _line = _parse_classifier_reply(raw, allowed_ids)
    return mid, conf


def _parse_classifier_reply(raw: str, allowed_ids: set[str]) -> tuple[str, float, int | None]:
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


def _numbered(code: str) -> str:
    return "\n".join(f"{i:>3}| {ln}" for i, ln in enumerate(code.splitlines(), start=1))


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
    timings: dict[str, float] = {}

    # ------------------------------------------------------------------
    # Step 1 — Deterministic Test Execution via Piston
    # ------------------------------------------------------------------
    problem = get_problem(problem_id)
    test_results: TestResults | None = None

    t_tests = time.perf_counter()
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

    timings["tests"] = round((time.perf_counter() - t_tests) * 1000, 1)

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
        # Step 2a — Critic (sequential; its output feeds Defender + Misconception)
        # Step 2b — Defender + Misconception classifier (concurrent)
        # Step 3  — Judge synthesises all three
        # --------------------------------------------------------------
        _CRITIC_SYSTEM = (
            "You are a senior engineer performing root-cause analysis on a student's DSA submission. "
            "Only report what the test output directly proves: "
            "(1) For each failing test, state: the input, expected output, actual output, and the line number where the logic diverges. "
            "(2) For syntax or runtime errors, quote the exact error message verbatim. "
            "(3) Identify the ROOT CAUSE, not the symptom: name the faulty operation, condition, or missing step rather than restating the test outcome. "
            "(4) When multiple tests fail for the same root cause, report it once and list the affected test IDs. "
            "(5) When all tests pass, analyse complexity only: name the specific operation that makes the solution suboptimal and compare it to the known optimal bound. "
            "(6) Never write corrected code, pseudocode, or suggest a fix. "
            "FORMAT — plain prose only, no bullet points, no numbered lists, no markdown headers. "
            "One paragraph per root cause: (a) line number and faulty construct, (b) why it is wrong, (c) the failing test that proves it."
        )
        _DEFENDER_SYSTEM = (
            "You are a mentor identifying genuine, evidence-backed strengths in a student's DSA submission. "
            "Do not repeat or rephrase the Critic's finding. "
            "(1) Only praise behaviour the passing tests directly confirm. For each passing test, name the test ID and explain why the code handles it correctly (cite the line). "
            "(2) If partially correct, state which category of inputs works and which does not, based solely on the test split. "
            "(3) If zero tests pass, you may acknowledge one correct structural decision visible in the source — only if genuinely present. Do not manufacture praise. "
            "(4) Never write corrected code, pseudocode, or suggest a fix. "
            "Respond in 0–3 sentences of plain prose — no bullet points, no markdown. "
            "0 sentences when nothing correct is visible; 1 when only structure is correct; "
            "up to 3 when multiple passing behaviours need naming (each sentence must cite a test ID and line)."
        )

        problem_meta = (
            f"Category: {problem.category}, Difficulty: {problem.difficulty}" if problem else ""
        )

        if test_results and test_results.status == "passed":
            critic_task = (
                f"All {test_results.summary.total} tests passed. "
                "Evaluate whether the time and space complexity is optimal for this problem. "
                "Name the specific operation or data structure that causes any suboptimality and the line it appears on. "
                "If the solution is already optimal, state that explicitly with a one-sentence justification."
            )
        elif test_results and test_results.reason in ("syntax_error", "runtime_error", "timeout"):
            critic_task = (
                f"The code raised a {test_results.reason.replace('_', ' ')} before any test logic ran. "
                "Quote the exact error message from the evidence, identify the line it points to in the numbered code, "
                "and state what syntactic or runtime condition caused it. Do not speculate about the intended algorithm."
            )
        else:
            critic_task = (
                f"{passed_info} "
                "For each distinct root cause, cite: (a) the line number in the numbered code where the flaw lives, "
                "(b) the specific operation or condition that is wrong, "
                "(c) one failing test input/expected/actual triple that proves it. "
                "If multiple failures share the same root cause, group them."
            )

        if test_results and test_results.status == "passed":
            defender_task = (
                f"All {test_results.summary.total} tests passed. "
                "Identify one genuine algorithmic or structural strength — name the specific design decision and the test cases that confirm it."
            )
        elif test_results and test_results.reason in ("syntax_error", "runtime_error", "timeout"):
            defender_task = (
                "The code did not execute. "
                "If and only if a correct structural decision is clearly visible in the source "
                "(e.g. the right data structure is chosen, the function signature matches the problem), name it once. "
                "Do not praise any logic that never ran."
            )
        else:
            defender_task = (
                f"{passed_info} "
                "Name the specific test IDs that pass, explain why the code handles those inputs correctly "
                "(cite the relevant line), and characterise what class of inputs the current implementation handles well."
            )

        critic_prompt = (
            f"Problem: {problem_title}{' (' + problem_meta + ')' if problem_meta else ''}\n"
            f"Test evidence:\n{evidence_str}\n\n"
            f"Code (line-numbered):\n{_numbered(code)}\n\n"
            f"Task: {critic_task}"
        )

        # Step 2a — Critic runs first (its output feeds both Defender and Misconception)
        logger.info("[AGENT: CRITIC] running via %s", llm_provider.get_llm().describe())
        critic_review = await _safe_generate(critic_prompt, _CRITIC_OPTS, critic_fallback, usage, system=_CRITIC_SYSTEM,
                                             agent="critic", timings=timings)
        logger.info("\n[CRITIC]\n%s\n%s", critic_review, _SEP)

        # Defender prompt is built after Critic so it can include the Critic's finding
        defender_prompt = (
            f"Problem: {problem_title}\n"
            f"Test evidence:\n{evidence_str}\n\n"
            f"Code (line-numbered):\n{_numbered(code)}\n\n"
            f"Critic's finding: {critic_review}\n\n"
            f"Task: {defender_task}"
        )

        # Step 2b — Defender + Misconception classifier run concurrently
        logger.info("[AGENT: DEFENDER] running via %s", llm_provider.get_llm().describe())
        logger.info("[AGENT: MISCONCEPTION CLASSIFIER] running (concurrent with Defender)")

        _MISCONCEPTION_SYSTEM = (
            "You are a DSA misconception classifier. Map the Critic's root cause onto exactly ONE of the seven categories below. "
            "Reason internally — do not output your reasoning. "
            "Output ONLY valid JSON with exactly three keys: id, confidence, line. No prose, no markdown, no extra keys.\n"
            "CATEGORIES (use these exact id strings):\n"
            "loop_boundary_error — wrong loop range, start/end index, or termination condition (flaw is in the loop header).\n"
            "indexing_error — wrong or out-of-bounds index, or pop/peek/dequeue on an empty container.\n"
            "conditional_logic_error — wrong comparison operator, boolean expression, or guard condition in an if/elif/while.\n"
            "algorithmic_logic_error — wrong operation sequence, data structure choice, or operand order.\n"
            "complexity_analysis_error — ALL tests pass but solution uses more time/space than the known lower bound. Never assign if any test fails.\n"
            "initialization_error — variable or data structure initialised to the wrong value or not initialised before the main logic.\n"
            "other_unspecified — evidence insufficient or flaw fits none of the above. Confidence must be <= 0.3.\n\n"
            "DISAMBIGUATION (apply when two categories seem to fit):\n"
            "loop_boundary vs conditional_logic: wrong token in range()/while iteration count → loop_boundary; wrong token in if/elif body → conditional_logic.\n"
            "indexing vs algorithmic_logic: wrong position accessed → indexing; right position but wrong operation → algorithmic_logic.\n"
            "initialization vs algorithmic_logic: flaw only in setup value → initialization; flaw during loop execution → algorithmic_logic.\n"
            "complexity_analysis vs algorithmic_logic: complexity_analysis requires ALL tests to pass; any failure → algorithmic_logic.\n\n"
            "INSUFFICIENT EVIDENCE: empty Critic review, stub code (only `pass`), or syntax/import error with no algorithmic content → other_unspecified, confidence 0.1, line null."
        )
        misconception_prompt = (
            f"Problem: {problem_title}\n"
            f"Critic's root-cause finding: \"{critic_review}\"\n"
            f"Test evidence:\n{evidence_str}\n\n"
            f"Code (line-numbered):\n{_numbered(code)}\n\n"
            f"Decision procedure — work through these checks in order and stop at the first match:\n"
            f"1. Do ALL tests pass AND is the solution provably suboptimal in time or space? → complexity_analysis_error\n"
            f"2. Is the flaw in a loop range(), a while-condition that controls iteration count, "
            f"or an off-by-one in the loop header? → loop_boundary_error\n"
            f"3. Is the flaw in accessing the wrong index, or calling pop/peek/top/dequeue on an empty container? → indexing_error\n"
            f"4. Is the flaw in an if/elif/while condition (wrong operator, missing guard, wrong branch)? → conditional_logic_error\n"
            f"5. Is the flaw in a variable or accumulator initialised to the wrong value before the main logic? → initialization_error\n"
            f"6. Is the flaw in the sequence of operations, the data structure chosen, or the operand order? → algorithmic_logic_error\n"
            f"7. Does the evidence not clearly support any of the above? → other_unspecified (confidence <= 0.3)\n\n"
            f"For \"line\": give the 1-based line number of the faulty construct in the numbered code above. "
            f"If no specific line can be identified (syntax error before execution, stub code), use null.\n\n"
            f'Respond ONLY with this JSON (no other text): '
            f'{{"id": "<one of the 7 ids>", "confidence": <0.0-1.0>, "line": <integer or null>}}'
        )
        defender_usage: list[dict] = []
        classifier_usage: list[dict] = []
        defender_timings: dict = {}
        classifier_timings: dict = {}

        (defender_review, raw_misc) = await asyncio.gather(
            _safe_generate(
                defender_prompt, _FAST_OPTS, defender_fallback, defender_usage,
                system=_DEFENDER_SYSTEM, agent="defender", timings=defender_timings,
            ),
            _safe_generate(
                misconception_prompt,
                {"max_tokens": 150, "temperature": 0.0},
                f'{{"id": "{FALLBACK_ID}", "confidence": 0.5}}',
                classifier_usage,
                system=_MISCONCEPTION_SYSTEM,
                agent="classifier",
                timings=classifier_timings,
            ),
        )
        usage.extend(defender_usage)
        usage.extend(classifier_usage)
        timings.update(defender_timings)
        timings.update(classifier_timings)

        logger.info("\n[DEFENDER]\n%s\n%s", defender_review, _SEP)
        logger.info("[MISCONCEPTION RAW] %r", raw_misc)
        misconception_id, model_confidence, model_line = _parse_classifier_reply(raw_misc, allowed_ids)
        misconception_confidence, evidence_line, confidence_band = weighted_confidence(
            model_confidence, model_line, code, test_results
        )
        recurrence_count = await repo.record_misconception(
            user_id=user_id,
            misconception_id=misconception_id,
            confidence=misconception_confidence,
        )

        # --------------------------------------------------------------
        # Step 4 — Judge (reconciles Critic + Defender into a Socratic hint)
        # --------------------------------------------------------------
        _JUDGE_SYSTEM = (
            "You are the lead interviewer synthesising a Critic/Defender debate into a 2-sentence Socratic hint. "
            "ARBITRATION — evaluate both agents against the test evidence before writing: "
            "(a) Accept a Critic claim only if supported by a failing test, quoted error, or unambiguous code flaw. "
            "(b) Accept a Defender claim only if supported by a passing test or structural decision in the code. "
            "(c) When they contradict, the test evidence is the tiebreaker. "
            "NO SOLUTION LEAKAGE — forbidden: corrected code, naming the correct algorithm or data structure, "
            "stating what value a variable should hold, or any phrasing that tells the student what to do. "
            "FORMAT — EXACTLY 2 sentences, no bullet points, no labels. "
            "S1: one concrete, evidence-backed observation (genuine strength or honest acknowledgement; no manufactured praise). "
            "S2: one Socratic question that (i) names a specific line, variable, operation, or test case, "
            "(ii) is answerable by inspecting the code, (iii) targets the Critic's root-cause flaw, (iv) does not imply the answer. "
            "When all tests pass, S2 must ask about a specific complexity trade-off."
        )
        judge_prompt = (
            f"Problem: {problem_title}. {passed_info}\n"
            f"Test evidence:\n{evidence_str}\n\n"
            f"Code (line-numbered):\n{_numbered(code)}\n\n"
            f"Critic: \"{critic_review}\"\n"
            f"Defender: \"{defender_review}\""
        )
        judge_response = await _safe_generate(judge_prompt, _FAST_OPTS, judge_fallback, usage, system=_JUDGE_SYSTEM,
                                              agent="judge", timings=timings)
        logger.info("\n[JUDGE]\n%s\n%s", judge_response, _SEP)

        # --------------------------------------------------------------
        # Step 5 — Complexity Agent (classifier already ran concurrently in step 2b)
        # --------------------------------------------------------------
        logger.info("[AGENT: COMPLEXITY] running")
        complexity_result = await _complexity_agent.analyze_structured(
            code=code,
            problem_title=problem_title,
            problem_difficulty=problem.difficulty if problem else "",
        )
        logger.info("[COMPLEXITY] %r", complexity_result)

        # --------------------------------------------------------------
        # Step 7 — Tutor (final Socratic guidance)
        # --------------------------------------------------------------
        logger.info("[AGENT: TUTOR] running")
        tutor_context = TutorAgent.build_context(
            code=code,
            execution_output=execution_output,
            complexity=complexity_result,
            attempt_number=recurrence_count + 1,
            problem_title=problem_title,
        )
        tutor_user_prompt = (
            f"Judge's synthesis: {judge_response}\n"
            f"Misconception: {misconception_id} (confidence {misconception_confidence:.2f}, line {evidence_line})"
        )
        final_response = await _tutor_agent.analyze(
            context=tutor_context, user_prompt=tutor_user_prompt
        )
        if not final_response.strip():
            final_response = judge_response
        logger.info("\n[TUTOR]\n%s\n%s", final_response, _SEP)
    else:
        # --------------------------------------------------------------
        # Single-prompt baseline: one call does assessment + label + hint
        # --------------------------------------------------------------
        _SINGLE_SYSTEM = (
            "You are a DSA tutor and misconception classifier. "
            "Analyse the student's code against the test evidence and return a JSON object. "
            "Rules: "
            "(1) Choose the misconception id that best matches the ROOT CAUSE, not the symptom. "
            "(2) The feedback must be exactly 2 sentences: one acknowledging a genuine strength, one Socratic question targeting the flaw. "
            "(3) Never write code or reveal the solution in the feedback. "
            "(4) Output ONLY valid JSON — no markdown, no extra text."
        )
        single_prompt = (
            f"Problem: {problem_title}\n"
            f"Code:\n{code}\n\n"
            f"Test evidence:\n{evidence_str}\n\n"
            f"Misconception taxonomy (pick exactly one id):\n{misconception_options}\n\n"
            f'Respond ONLY: {{"id": "<taxonomy_id>", "confidence": <0.0-1.0>, "line": <1-based line number of the faulty code>, '
            f'"feedback": "<sentence 1: genuine strength>. <sentence 2: Socratic question targeting the flaw>"}}'
        )
        raw = await _safe_generate(
            single_prompt,
            {"max_tokens": 300, "temperature": 0.3},
            _json.dumps({"id": FALLBACK_ID, "confidence": 0.5, "feedback": judge_fallback}),
            usage,
            system=_SINGLE_SYSTEM,
            agent="single",
            timings=timings,
        )
        misconception_id, model_confidence, model_line = _parse_classifier_reply(raw, allowed_ids)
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
        complexity_result: dict | None = None

    same_misconception_streak = recurrence_count >= 2

    # ------------------------------------------------------------------
    # Step 8 — Assemble agent logs + persist mastery signal
    # ------------------------------------------------------------------
    test_line = (
        f"[TESTS] {test_results.summary.passed}/{test_results.summary.total} passed ({test_results.reason})"
        if test_results
        else f"[EXECUTION] Exit code {exit_code}"
    )
    if mode == "multi":
        complexity_log = (
            f"[COMPLEXITY] time={complexity_result.get('time_complexity')} "
            f"space={complexity_result.get('space_complexity')} "
            f"optimal={complexity_result.get('is_optimal')}"
        ) if complexity_result else "[COMPLEXITY] skipped"
        agent_logs = [
            test_line,
            f"[CRITIC] {critic_review}",
            f"[DEFENDER] {defender_review}",
            f"[JUDGE] {judge_response}",
            f"[CLASSIFIER] {misconception_id} (confidence {misconception_confidence:.2f})",
            complexity_log,
            f"[TUTOR] {final_response}",
        ]
    else:
        agent_logs = [test_line, f"[SINGLE] {final_response}"]
        complexity_result = None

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
        test_results=test_results,
        eval_mode=mode,
        llm_backend=llm_provider.get_llm().describe(),
        llm_latency_ms=round(sum(u["latency_ms"] for u in usage), 1),
        rate_limit_wait_ms=round(sum(u.get("rate_limit_wait_ms", 0.0) for u in usage), 1),
        agent_timings_ms=timings,
        misconception_model_confidence=model_confidence,
        confidence_band=confidence_band,
        total_latency_ms=round(total_ms, 1),
        llm_calls=len(usage),
        prompt_tokens=sum(u["prompt_tokens"] for u in usage),
        completion_tokens=sum(u["completion_tokens"] for u in usage),
        complexity=complexity_result,
    )
