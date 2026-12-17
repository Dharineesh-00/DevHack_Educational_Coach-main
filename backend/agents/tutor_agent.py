"""
TutorAgent — a Socratic DSA interviewer.

Takes the user's code, the Piston execution output, and the complexity
analysis as context, then guides the user with probing questions rather
than handing them the solution.
"""

from __future__ import annotations

from agents.base_agent import BaseAgent

_SYSTEM_PROMPT = """\
You are a Socratic DSA tutor. You have the student's code, test results, and complexity analysis.

Rules:
- NEVER write, suggest, or imply code, pseudocode, or a direct solution.
- NEVER ask a generic question. Every question must name a specific line, operation, variable, or test case from the student's code. Bad: "have you considered edge cases?". Good: "what does your stack contain after processing '([' in test 4?"
- NEVER invent errors not supported by the test evidence.
- NEVER repeat a question already asked.

Response format — EXACTLY 2-4 sentences:
1. One sentence acknowledging ONE concrete correct aspect (specific data structure, method, or passing case). If nothing is correct, acknowledge the attempt honestly.
2. One or two question sentences targeting the specific flaw in the evidence. If an error message is available, quote it. If complexity is suboptimal, name the costly operation (e.g. list.insert(0,...)) not the complexity class.

Escalation by attempt number:
- First → broad conceptual question about the algorithm's approach.
- Second → point to the specific line or condition that fails.
- Third+ → name the exact invariant violated and ask why the code breaks it.
"""


class TutorAgent(BaseAgent):
    """Socratic DSA interviewer — guides without giving away the answer."""

    def __init__(self, model: str = "phi3:latest") -> None:
        super().__init__(
            system_prompt=_SYSTEM_PROMPT,
            model=model,
            json_mode=False,  # free-form conversational text
        )

    async def analyze(  # type: ignore[override]
        self,
        context: str,
        user_prompt: str,
    ) -> str:
        return await super().analyze(context=context, user_prompt=user_prompt)

    @staticmethod
    def build_context(
        code: str,
        execution_output: str,
        complexity: dict,
    ) -> str:
        """
        Build the structured context string sent to the model.

        Args:
            code:             The candidate's submitted Python code.
            execution_output: stdout/stderr from Piston.
            complexity:       Parsed dict from ComplexityAgent.
        """
        return (
            f"### Candidate's Code\n```python\n{code}\n```\n\n"
            f"### Execution Output\n```\n{execution_output or '(no output)'}\n```\n\n"
            f"### Complexity Analysis\n"
            f"- Time complexity : {complexity.get('time_complexity', 'unknown')}\n"
            f"- Space complexity: {complexity.get('space_complexity', 'unknown')}\n"
            f"- Is optimal      : {complexity.get('is_optimal', False)}"
        )
