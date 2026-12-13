"""Closed misconception taxonomy (Table IV of the Atlas DSA Tutor paper).

The same seven categories are used for every problem so that classification
results are comparable across problems and evaluation configurations.
"""

from __future__ import annotations


TAXONOMY: list[dict[str, str]] = [
    {
        "id": "loop_boundary_error",
        "description": "Wrong loop start, end, or termination (skips or overruns elements)",
    },
    {
        "id": "indexing_error",
        "description": "Wrong or invalid element position, e.g. reading the wrong index or popping/peeking an empty stack",
    },
    {
        "id": "conditional_logic_error",
        "description": "Wrong condition, comparison, or check order (e.g. >= instead of >, missing type/emptiness check)",
    },
    {
        "id": "algorithmic_logic_error",
        "description": "Wrong operation sequence or state update (e.g. wrong operand order, missing push/pop, wrong data structure)",
    },
    {
        "id": "complexity_analysis_error",
        "description": "Correct output, but time or memory complexity is worse than required",
    },
    {
        "id": "initialization_error",
        "description": "Wrong initial value, base case, or reset of state",
    },
    {
        "id": "other_unspecified",
        "description": "No listed category fits the evidence",
    },
]

TAXONOMY_IDS: list[str] = [item["id"] for item in TAXONOMY]
FALLBACK_ID = "other_unspecified"


def get_misconceptions(problem_id: str = "") -> list[dict[str, str]]:
    """Return the closed taxonomy (shared by all problems)."""
    return TAXONOMY
