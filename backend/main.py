from dotenv import load_dotenv

load_dotenv()

import logging

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import httpx

import orchestrator
from db.sql_repo import SQLMetricsRepository
from services import llm_provider
from services.test_runner import ExecutionDetail, TestResults

_metrics_repo = SQLMetricsRepository()

# ------------------------------------------------------------------
# Logging — prints agent discussion to the uvicorn terminal.
# Change level to logging.WARNING (or remove) when no longer needed.
# ------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(name)s  %(levelname)s%(message)s",
    datefmt="%H:%M:%S",
)

app = FastAPI(
    title="DSA Tutor API",
    description=(
        "Submit Python code for execution, automated complexity analysis, "
        "and Socratic tutoring feedback powered by a local LLM."
    ),
    version="2.0.0",
)

# ---------------------------------------------------------------------------
# CORS — allow the Vite dev server (and any localhost port) to call the API
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:5175",
        "http://localhost:5176",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5175",
    ],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1|172\.\d+\.\d+\.\d+):\d+",
    allow_credentials=True,
    allow_methods=["*"],   # includes OPTIONS so preflight passes
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class CodeRequest(BaseModel):
    language: str = Field(
        default="python",
        min_length=1,
        description="Programming language identifier supported by Piston (e.g. 'python').",
        examples=["python"],
    )
    code: str = Field(
        ...,
        min_length=1,
        description="Source code to execute and analyse.",
        examples=["def add(a, b):\n    return a + b\nprint(add(1, 2))"],
    )
    user_id: str = Field(
        default="anonymous",
        min_length=1,
        description="Learner identifier used to track mastery progress.",
        examples=["user_42"],
    )
    problem_id: str = Field(
        default="valid-parentheses",
        description="Problem identifier slug (e.g. 'valid-parentheses' or 'valid_parentheses').",
        examples=["valid-parentheses"],
    )
    eval_mode: str | None = Field(
        default=None,
        description="'multi' (Critic/Defender/Judge, default) or 'single' (single-prompt baseline).",
    )


class MisconceptionDetail(BaseModel):
    id: str
    confidence: float
    evidence_line: int


class TrajectoryDetail(BaseModel):
    recurrence_count: int
    same_misconception_streak: bool


class SubmitResponse(BaseModel):
    # Execution details
    language: str
    version: str
    stdout: str
    stderr: str
    execution_output: str
    exit_code: int

    # Agent debate — rendered in the React agent terminal
    agent_logs: list[str]
    tutor_response: str

    # Misconception pipeline (contract-aligned nested objects)
    misconception: MisconceptionDetail
    trajectory: TrajectoryDetail

    # Real deterministic test execution results
    test_results: TestResults | None = None
    execution: ExecutionDetail | None = None

    # Complexity analysis result
    complexity: dict | None = None

    # Evaluation metadata (latency / token cost)
    metrics: dict | None = None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.post(
    "/submit",
    response_model=SubmitResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit code for execution, analysis, and tutoring",
)
async def submit_code(payload: CodeRequest) -> SubmitResponse:
    """
    Deterministic Test Execution & Good Cop / Bad Cop Interview Panel:

    1. **Execute** deterministic test harness via Piston.
    2. **Critic** roasts the code based on test evidence.
    3. **Defender** counters the Critic and highlights strengths.
    4. **Judge** reconciles both arguments.
    5. **Misconception Classifier** identifies the underlying error.
    6. **Complexity Agent** analyses efficiency.
    7. **Tutor** provides final Socratic guidance.

    Returns ``test_results``, ``agent_logs``, ``complexity``, and ``tutor_response``.
    """
    try:
        result = await orchestrator.run(
            code=payload.code,
            language=payload.language,
            user_id=payload.user_id,
            problem_id=payload.problem_id,
            repo=_metrics_repo,
            eval_mode=payload.eval_mode,
        )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="A downstream service (Piston or Ollama) timed out. Please try again.",
        )
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Downstream service error: HTTP {exc.response.status_code}",
        )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Could not reach a downstream service: {exc}",
        )

    return SubmitResponse(
        language=result.language,
        version=result.version,
        stdout=result.stdout,
        stderr=result.stderr,
        execution_output=result.execution_output,
        exit_code=result.exit_code,
        agent_logs=result.agent_logs,
        tutor_response=result.tutor_feedback,
        misconception=MisconceptionDetail(
            id=result.misconception_id,
            confidence=result.misconception_confidence,
            evidence_line=result.misconception_evidence_line,
        ),
        trajectory=TrajectoryDetail(
            recurrence_count=result.recurrence_count,
            same_misconception_streak=result.same_misconception_streak,
        ),
        test_results=result.test_results,
        execution=result.test_results.execution if result.test_results else None,
        complexity=result.complexity,
        metrics={
            "eval_mode": result.eval_mode,
            "llm_backend": result.llm_backend,
            "total_latency_ms": result.total_latency_ms,
            "llm_latency_ms_sum": result.llm_latency_ms,
            "llm_calls": result.llm_calls,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "agent_timings_ms": result.agent_timings_ms,
            "confidence_band": result.confidence_band,
        },
    )


@app.get("/health", summary="Report which LLM backend is configured")
async def health() -> dict:
    return {"status": "ok", "llm": llm_provider.get_llm().describe()}


@app.get(
    "/attempts/{user_id}/{misconception_id}",
    response_model=list[dict],
    summary="Get recent attempts for a misconception",
)
async def get_recent_attempts(user_id: str, misconception_id: str) -> list[dict]:
    attempts = await _metrics_repo.get_recent_attempts(user_id, misconception_id)
    logging.getLogger(__name__).info(
        "[ATTEMPTS] user_id=%r misconception_id=%r returning=%r",
        user_id,
        misconception_id,
        attempts,
    )
    return attempts


# ---------------------------------------------------------------------------
# /chat  — direct chatbot conversation
# ---------------------------------------------------------------------------

_CHAT_SYSTEM = """\
You are a Socratic tutor for a DSA platform covering exactly four stack-based problems: Valid Parentheses, Min Stack, Daily Temperatures, and Evaluate Reverse Polish Notation.

Rules — never break these:
- NEVER write code, pseudocode, or reveal the solution.
- NEVER answer questions outside these four problems. Politely redirect to stack problems.
- If the student asks for the direct answer, respond with a question that makes them reason toward it.

How to respond:
1. Ground your response in the student's code or error — no generic advice.
2. Ask 1–2 targeted questions; if asking 2, make the second more specific than the first.
3. If the student is stuck on the same concept after 2 exchanges, replace your questions with one hand-tracing prompt (e.g. "what happens to your stack when the input is just ')'?").
4. Keep responses to 1–3 sentences: at least 1 grounding sentence, followed by 1–2 questions. No bullet points, no markdown.
"""


def _offline_tutor_reply() -> str:
    return (
        "Start with a tiny example and ask what must remain true after each step. "
        "What information does your algorithm need to remember, and when is it "
        "safe to discard it? Use that invariant to choose the next data-structure "
        "operation, then test an edge case such as an empty input or a single item."
    )


class ChatMessage(BaseModel):
    role: str = Field(..., description="'user' or 'assistant'")
    content: str = Field(..., min_length=1)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(
        ...,
        description="Full conversation history including the new user message.",
    )


class ChatResponse(BaseModel):
    reply: str


@app.post(
    "/chat",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Chat with the DSA Tutor",
)
async def chat(payload: ChatRequest) -> ChatResponse:
    """
    Send a conversation history and receive the tutor's next reply.
    Uses the configured LLM_PROVIDER; falls back to a canned Socratic reply when offline.
    """
    messages = [{"role": "system", "content": _CHAT_SYSTEM}] + [
        {"role": m.role, "content": m.content} for m in payload.messages
    ]
    try:
        reply = await llm_provider.get_llm().chat(messages, options={"max_tokens": 200})
    except Exception as exc:  # provider unreachable, bad key, offline mode, rate limit
        logging.getLogger(__name__).warning("[chat] LLM unavailable, offline reply: %s", exc)
        return ChatResponse(reply=_offline_tutor_reply())
    return ChatResponse(reply=reply or _offline_tutor_reply())
