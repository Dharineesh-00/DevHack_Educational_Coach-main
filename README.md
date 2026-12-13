# DevHack Educational Coach — DSA Tutor

An AI-powered, full-stack Data Structures & Algorithms tutoring platform that runs a **Good Cop / Bad Cop Interview Panel** on every code submission. Powered by **Groq or OpenRouter** (OpenAI-compatible APIs, agents run in parallel) with a local **Ollama** fallback, a live Monaco code editor, a Socratic chatbot, and an agent debate terminal.

---

## Features

- **Socratic Tutor Chat** — Ask questions and get guided hints, never direct answers
- **AI Agent Debate Panel** — Three agents (Critic, Defender, Judge) review your code in real time
- **Code Execution** — Runs your Python code via the Piston API
- **Complexity Analysis** — Automatic time/space complexity detection
- **LeetCode-style Problems** — Curated DSA problem set with starter code
- **Pluggable LLM backend** — Groq, OpenRouter or local Ollama, chosen with `LLM_PROVIDER`
- **Misconception tracking** — closed 7-category taxonomy with per-learner recurrence

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React 19, Vite, Tailwind CSS v4, Monaco Editor |
| Backend | Python 3.13, FastAPI, uvicorn |
| LLM | Groq / OpenRouter (OpenAI-compatible) or local Ollama |
| Code Runner | Piston API (local subprocess fallback for dev) |
| Storage | SQLite (misconception history) |
| HTTP Client | httpx (async) |

---

## Project Structure

```
project2/
├── backend/
│   ├── main.py              # FastAPI app — /submit and /chat endpoints
│   ├── orchestrator.py      # Agent debate pipeline
│   ├── agents/
│   │   ├── base_agent.py
│   │   ├── complexity_agent.py
│   │   └── tutor_agent.py
│   ├── services/
│   │   ├── llm_client.py    # OpenRouter client with fallback models
│   │   └── piston_runner.py # Piston code execution client
│   └── db/
│       ├── base_repo.py
│       └── mock_repo.py
└── frontend-new/
    ├── src/
    │   ├── App.jsx          # Main React app
    │   └── main.jsx
    ├── package.json
    └── vite.config.js
```

---

## Getting Started

### Prerequisites

- Python 3.11+
- Node.js 18+
- An API key for **Groq** (https://console.groq.com/keys) or **OpenRouter** (https://openrouter.ai/keys). Both have free tiers. Ollama works too if you prefer a local model.
- Optional: a local Piston server (`PISTON_API_URL`, default `http://localhost:2000`). If it is not running, the backend runs Python locally with a subprocess (fine for development, **not sandboxed**).

### 1. Clone

```bash
git clone https://github.com/Dharineesh-00/DevHack_Educational_Coach-main.git
cd DevHack_Educational_Coach-main
```

### 2. Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env      # Windows: copy .env.example .env
# edit .env: set LLM_PROVIDER and the matching API key

uvicorn main:app --reload --port 8000
```

Check it: `http://localhost:8000/health` shows the LLM backend in use, `http://localhost:8000/docs` has the API docs.

### 3. Frontend

```bash
cd frontend-new
npm install
npm run dev
```

Open `http://localhost:5173`. The Vite dev server proxies `/api` to `http://localhost:8000` (or set `VITE_API_URL`).

### 4. Tests

```bash
cd backend
LLM_PROVIDER=offline python -m pytest tests -q
LLM_PROVIDER=offline python verify_recurrence.py
```

---

## LLM Configuration

Set these in `backend/.env`:

| Variable | Meaning |
|---|---|
| `LLM_PROVIDER` | `groq`, `openrouter`, `ollama` or `offline`. If unset: Groq if `GROQ_API_KEY` is set, else OpenRouter if `OPENROUTER_API_KEY` is set, else Ollama. |
| `GROQ_API_KEY` / `OPENROUTER_API_KEY` | API key for the chosen provider. Never commit it. |
| `LLM_MODEL` | Optional model override. Defaults: Groq `llama-3.1-8b-instant`, OpenRouter `meta-llama/llama-3.3-70b-instruct:free`. |
| `OLLAMA_MODEL` / `OLLAMA_BASE_URL` | Local model (default `qwen2.5-coder:1.5b` at `http://localhost:11434`). |
| `EVAL_MODE` | `multi` (Critic/Defender/Judge, default) or `single` (single-prompt baseline). Can also be sent per request as `eval_mode`. |

If the provider is unreachable (no key, rate limit, network), `/submit` and `/chat` still answer with problem-specific Socratic fallback hints instead of failing. Groq/OpenRouter 429 responses are retried with backoff.

---

## Agent Pipeline

1. **Deterministic tests** run the submission against fixed test cases (Piston, or the local fallback).
2. **Critic** and **Defender** run **concurrently** (`asyncio.gather`) on the same code and test evidence.
3. **Misconception classifier** maps the Critic's review onto the 7-category taxonomy (Table IV of the paper): `loop_boundary_error`, `indexing_error`, `conditional_logic_error`, `algorithmic_logic_error`, `complexity_analysis_error`, `initialization_error`, `other_unspecified`.
4. **Trajectory**: the label is stored per learner in SQLite; the recurrence count drives escalation.
5. **Judge** reconciles both views and the learner history into a 2-sentence Socratic hint (no code).

Each `/submit` response includes a `metrics` object with total latency, LLM calls and token counts.

---

## Reproducing the paper's evaluation (Table V)

`backend/eval/submissions.json` holds 10 labelled incorrect submissions across the four problems (two per category where possible). The labels are a starting point: have both annotators confirm or change them before reporting numbers.

```bash
cd backend
python eval/run_benchmark.py                    # single-prompt vs multi-agent, uses .env
python eval/run_benchmark.py --repeats 3        # average over 3 runs
python eval/run_benchmark.py --delay 2          # slow down for free-tier rate limits
```

It prints and saves (`eval/results/*.md` and `*.json`) accuracy, macro-F1, a one-vs-rest confusion matrix per category (TP/FP/FN/TN, precision, recall, F1), mean/median latency per submission and token consumption, for both configurations on the same model and inputs.

---

## Problems Included

| # | Title | Difficulty |
|---|-------|------------|
| 1 | Valid Parentheses | Easy |
| 2 | Min Stack | Medium |
| 3 | Daily Temperatures | Medium |
| 4 | Evaluate Reverse Polish Notation | Medium |

---

## License

MIT License — free to use, modify, and distribute.

---

## Author

**Dharineesh** — [GitHub](https://github.com/Dharineesh-00)
