"""
ComplexityAgent — analyses Python code and returns a structured JSON object.

Response schema (enforced via Ollama JSON mode)::

    {
        "time_complexity":  "O(n log n)",
        "space_complexity": "O(n)",
        "is_optimal":       true | false
    }
"""

from __future__ import annotations

import json

from agents.base_agent import BaseAgent

_SYSTEM_PROMPT = """\
Output ONLY this JSON structure, no markdown, no prose:
{"time_complexity": "O(?)", "space_complexity": "O(?)", "is_optimal": true|false, "reasoning": "<one sentence>"}

Time complexity:
- Count iterations as a function of n. Nested loops multiply; a loop inside recursion multiplies too.
- Built-ins: sorted()/sort()=O(n log n); append/pop()=O(1) amortised; insert/remove/in on list=O(n); dict/set lookup=O(1) avg; slice s[i:j]=O(j-i), so s[1:] inside a loop=O(n) per call.
- Recursion: solve the recurrence (e.g. T(n)=2T(n/2)+O(n)→O(n log n); T(n)=T(n-1)+O(1)→O(n)).
- Report the tightest correct upper bound.

Space complexity (auxiliary only — exclude the input unless it is copied):
- Stack depth n=O(n); single counter=O(1); hash map of n entries=O(n); recursion call stack depth n=O(n).
- sorted() copies the input: count that as O(n) auxiliary.

is_optimal:
- true ONLY if the algorithm matches the known lower bound for the specific problem in the user prompt AND both time and space are optimal.
- false if no problem is stated (write "problem context unknown" in reasoning), or if either time or space is worse than the known bound.

On unparseable/syntax-error code return:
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

    async def analyze_structured(self, code: str) -> dict:
        """
        Convenience wrapper — parses the JSON string and returns a ``dict``.

        Returns a safe fallback dict if the model returns invalid JSON.
        """
        try:
            raw = await self.analyze(
                context=code,
                user_prompt="Analyse the time complexity, space complexity, and optimality of the code above.",
            )
        except Exception as exc:  # model unreachable (e.g. Ollama not running): same safe fallback
            return {
                "time_complexity": "unknown",
                "space_complexity": "unknown",
                "is_optimal": False,
                "_raw": f"model unavailable: {exc}",
            }
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            # Graceful fallback — the model occasionally wraps JSON in markdown
            # even with json_mode; try to extract the first {...} block.
            import re
            match = re.search(r"\{.*?\}", raw, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except json.JSONDecodeError:
                    pass
            return {
                "time_complexity": "unknown",
                "space_complexity": "unknown",
                "is_optimal": False,
                "_raw": raw,
            }
