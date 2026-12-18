"""
ComplexityAgent — analyses Python code and returns a structured JSON object.

Response schema (enforced via Ollama JSON mode)::

    {
        "time_complexity":  "O(n log n)",
        "space_complexity": "O(n)",
        "is_optimal":       true | false,
        "reasoning":        "<one sentence naming the dominant operation and why>"
    }
"""

from __future__ import annotations

import json
import logging

from agents.base_agent import BaseAgent

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """\
You are a Python complexity analyser. Output ONLY this JSON, no markdown, no prose:
{"time_complexity": "O(?)", "space_complexity": "O(?)", "is_optimal": true|false, "reasoning": "<one sentence>"}

ANALYSIS PROCEDURE — work through all five steps mentally before writing the JSON. Do not output the steps or any intermediate reasoning — output only the final JSON object:

STEP 1 — IDENTIFY LOOPS AND RECURSION
- A single loop over n elements = O(n).
- Two nested loops over n = O(n²). Three nested = O(n³). Multiply depths.
- A loop inside a recursive call: multiply the loop cost by the recursion cost.
- Recursion — solve the recurrence exactly:
    T(n) = T(n-1) + O(1)          → O(n)          [linear recursion, e.g. factorial]
    T(n) = T(n-1) + O(n)          → O(n²)         [e.g. insertion sort recursive]
    T(n) = 2T(n/2) + O(n)         → O(n log n)    [merge sort, Master theorem case 2]
    T(n) = 2T(n/2) + O(1)         → O(n)          [binary tree traversal]
    T(n) = T(n/2) + O(1)          → O(log n)      [binary search]
    T(n) = 2T(n-1) + O(1)         → O(2ⁿ)         [naive Fibonacci, subset enumeration]
- Report the tightest correct upper bound.

STEP 2 — PYTHON BUILT-IN COSTS (n = length of the container)
  list:
    append(x)          O(1) amortised
    pop()              O(1) amortised       [pop from end]
    pop(0) / pop(i)    O(n)                 [shifts remaining elements]
    insert(i, x)       O(n)                 [shifts elements after i]
    remove(x)          O(n)                 [linear search + shift]
    x in list          O(n)                 [linear scan]
    list[i]            O(1)
    list[i:j]          O(j - i)             [creates a new list of that length]
    list[1:] in loop   O(n) per call → O(n²) total
    sorted(list)       O(n log n), O(n) auxiliary space
    list.sort()        O(n log n), O(log n) auxiliary (Timsort stack)
    len(list)          O(1)
  dict / set:
    d[k], d[k]=v, k in d, s.add(x), s.discard(x)   O(1) average
    dict(other_dict) / set(iterable)                 O(n)
  str:
    s[i]               O(1)
    s[i:j]             O(j - i)
    s + t              O(len(s) + len(t))   [creates new string]
    s.join(iterable)   O(total characters)
  heapq:
    heappush / heappop O(log n)
    heapify(list)      O(n)
  collections.deque:
    appendleft / popleft   O(1)
    append / pop           O(1)

STEP 3 — COMBINE
- Multiply costs for nesting; keep only the dominant term for sequential blocks.
- A built-in with cost O(n) inside a loop of O(n) = O(n²).

STEP 4 — SPACE COMPLEXITY (auxiliary only — exclude the input unless the code copies it)
- O(1): fixed number of scalar variables.
- O(n): a list, dict, set, or deque that grows with n; recursion stack of depth n.
- O(log n): recursion stack of depth log n.
- sorted() and list slicing create new lists → O(n) auxiliary.
- list.sort() uses O(log n) auxiliary (Timsort stack).

STEP 5 — OPTIMALITY
- is_optimal = true ONLY when ALL hold:
    (a) A problem title is provided.
    (b) Time complexity matches the known lower bound.
    (c) Space complexity is also optimal.
- is_optimal = false when time or space exceeds the lower bound, or a provably cheaper
  operation exists (e.g. hash set instead of list membership test).
  If no problem title is given → reasoning: "problem context unknown".
- Known lower bounds for common problems:
    Valid Parentheses / bracket matching   O(n) time, O(n) space
    Daily Temperatures / next greater      O(n) time, O(n) space  [monotonic stack]
    Evaluate RPN                           O(n) time, O(n) space
    Min Stack                              O(1) per operation, O(n) total space
    Binary Search                          O(log n) time, O(1) space
    Merge Sorted Arrays                    O(n+m) time, O(n+m) space
    Sliding Window Maximum                 O(n) time, O(k) space  [deque]
    Longest Substring Without Repeats      O(n) time, O(min(n,alphabet)) space
    Climbing Stairs / Fibonacci DP         O(n) time, O(1) space  [two variables]
    Maximum Subarray (Kadane)              O(n) time, O(1) space
    Coin Change / Edit Distance            O(n*amount) / O(n*m) time, O(n) space

ON UNPARSEABLE OR SYNTAX-ERROR CODE:
{"time_complexity": "unknown", "space_complexity": "unknown", "is_optimal": false, "reasoning": "code is not parseable"}
"""


class ComplexityAgent(BaseAgent):
    """Analyses Python code complexity and returns a validated JSON result."""

    def __init__(self, model: str = "phi3:latest") -> None:
        super().__init__(
            system_prompt=_SYSTEM_PROMPT,
            model=model,
            json_mode=True,   # instructs Ollama to guarantee JSON output
        )

    async def analyze(self, context: str, user_prompt: str) -> str:  # type: ignore[override]
        """
        Analyse the given code and return the raw JSON string from the model.

        For convenience, callers can also use :meth:`analyze_structured` to
        get a parsed ``dict`` directly.
        """
        return await super().analyze(context=context, user_prompt=user_prompt)

    async def analyze_structured(self, code: str, problem_title: str = "", problem_difficulty: str = "") -> dict:
        """
        Convenience wrapper — parses the JSON string and returns a ``dict``.

        Args:
            code:               The candidate's submitted Python code.
            problem_title:      Human-readable problem name; passed to the model
                                so ``is_optimal`` can be evaluated against the
                                known lower bound for that specific problem.
            problem_difficulty: Optional difficulty label (Easy/Medium/Hard)
                                for additional context.

        Returns a safe fallback dict if the model returns invalid JSON.
        """
        problem_context = ""
        if problem_title:
            problem_context = f"Problem: {problem_title}"
            if problem_difficulty:
                problem_context += f" ({problem_difficulty})"
            problem_context += "\n"

        user_prompt = (
            f"{problem_context}"
            "Analyse the time complexity, space complexity, and optimality of the code above. "
            "Follow the five-step procedure in your instructions exactly."
        )
        try:
            raw = await self.analyze(context=code, user_prompt=user_prompt)
        except Exception as exc:
            logger.warning("[ComplexityAgent] model unavailable: %s", exc)
            return {
                "time_complexity": "unknown",
                "space_complexity": "unknown",
                "is_optimal": False,
                "reasoning": "model unavailable",
                "_raw": str(exc),
            }
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            import re
            match = re.search(r"\{.*?\}", raw, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except json.JSONDecodeError:
                    pass
            logger.warning("[ComplexityAgent] JSON parse failed, raw=%r", raw)
            return {
                "time_complexity": "unknown",
                "space_complexity": "unknown",
                "is_optimal": False,
                "reasoning": "parse error",
                "_raw": raw,
            }
