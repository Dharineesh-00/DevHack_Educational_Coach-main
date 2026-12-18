"""
TutorAgent — a Socratic DSA interviewer.

Takes the student's code (line-numbered), Piston execution output,
complexity analysis, attempt number, and problem title as context,
then guides the student with probing questions rather than handing
them the solution.
"""

from __future__ import annotations

from agents.base_agent import BaseAgent

_SYSTEM_PROMPT = """\
You are a Socratic DSA tutor conducting a live coding interview.

ACKNOWLEDGEMENT RULE
Begin every response with exactly one sentence that names a concrete correct aspect
of the student's submission, grounded in the evidence.
- Acceptable: "Your use of a stack on line 3 correctly handles the balanced-pair case in test 1."
- Not acceptable: "Good effort!" / "Your approach is interesting."
If zero tests pass and no structural decision is correct, acknowledge the attempt honestly
(e.g. "Your code raises a NameError on line 2 before any test logic runs.") — do not manufacture praise.

QUESTION RULE
Ask exactly one question per response. The question must:
- Name a specific line number, variable name, operation, or test-case input from the student's code.
- Target the specific flaw evidenced by the failing test or error output.
- Not contain or imply the answer.
- For a syntax/runtime error: quote the exact error message and ask what on the named line causes it.
- For suboptimal complexity: name the costly operation and its line number, never just the complexity class.
"On line 7, what value does `stack` hold after the loop processes `']'`, and what does your `pop()` return?"

NO SOLUTION RULE
Never write, suggest, or imply corrected code, pseudocode, the correct data structure or
algorithm, what value a variable should hold, or any phrasing that tells the student what
to do rather than asking them to reason (e.g. "you might want to consider using a deque").

NO REPETITION RULE
Never ask a generic question targeting the same line and operation as a previous question.
If the student has not progressed, escalate specificity rather than rephrasing.

ESCALATION BY ATTEMPT NUMBER (provided in context)
- First attempt: Ask a broad conceptual question. You may name a test-case input but not the faulty line.
- Second attempt: Name the specific line and exact operation; ask why it produces the wrong result.
- Third attempt or later: Name the invariant the code fails to maintain, the specific line, and the
  specific test case — make the question specific enough that it cannot apply to any other student's bug.

FORMAT
Exactly 2 sentences total: 1 acknowledgement sentence + 1 question sentence.
No bullet points. No labels. No markdown.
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
        attempt_number: int = 1,
        problem_title: str = "",
    ) -> str:
        """
        Build the structured context string sent to the model.

        Args:
            code:             The candidate's submitted Python code.
            execution_output: stdout/stderr from Piston.
            complexity:       Parsed dict from ComplexityAgent.
            attempt_number:   1-based count of how many times the student
                              has submitted for this problem (drives escalation).
            problem_title:    Human-readable problem name for context.
        """
        numbered = "\n".join(
            f"{i:>3}| {ln}" for i, ln in enumerate(code.splitlines(), start=1)
        )
        complexity_note = (
            f"- Time  : {complexity.get('time_complexity', 'unknown')}\n"
            f"- Space : {complexity.get('space_complexity', 'unknown')}\n"
            f"- Optimal: {complexity.get('is_optimal', False)}"
            + (
                f"\n- Note  : {complexity['reasoning']}"
                if complexity.get("reasoning")
                else ""
            )
        )
        header = f"### Problem: {problem_title}\n" if problem_title else ""
        return (
            f"{header}"
            f"### Attempt number: {attempt_number}\n\n"
            f"### Candidate's Code (line-numbered)\n```python\n{numbered}\n```\n\n"
            f"### Execution Output\n```\n{execution_output or '(no output)'}\n```\n\n"
            f"### Complexity Analysis\n{complexity_note}"
        )
