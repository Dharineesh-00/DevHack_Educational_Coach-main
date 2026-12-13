"""
Problem and test case definitions for deterministic DSA code evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TestCase:
    """Represents a single deterministic test case."""
    test_id: int
    args: list[Any]
    expected: Any


@dataclass(frozen=True)
class ProblemDefinition:
    """Represents a problem configuration for the test runner."""
    problem_id: str
    title: str
    entrypoint: str
    test_cases: list[TestCase]
    # "function": call entrypoint(*args).  "design": entrypoint is a class;
    # args = [operations, arguments] in LeetCode style and expected is the
    # list of return values (None for the constructor / void methods).
    kind: str = "function"
    # Problem-specific Socratic hint used when no LLM is reachable.
    offline_hint: str = "What must stay true after each step of your loop, and which edge case breaks it?"


# Phase 1 Test Cases
TEST_CASES: dict[str, list[dict[str, Any]]] = {
    "valid_parentheses": [
        {
            "test_id": 1,
            "args": ["()"],
            "expected": True,
        },
        {
            "test_id": 2,
            "args": ["()[]{}"],
            "expected": True,
        },
        {
            "test_id": 3,
            "args": ["(]"],
            "expected": False,
        },
        {
            "test_id": 4,
            "args": ["([)]"],
            "expected": False,
        },
        {
            "test_id": 5,
            "args": [""],
            "expected": True,
        },
        {
            "test_id": 6,
            "args": ["]"],
            "expected": False,
        },
    ],
    "daily_temperatures": [
        {"test_id": 1, "args": [[73, 74, 75, 71, 69, 72, 76, 73]], "expected": [1, 1, 4, 2, 1, 1, 0, 0]},
        {"test_id": 2, "args": [[30, 40, 50, 60]], "expected": [1, 1, 1, 0]},
        {"test_id": 3, "args": [[30, 60, 90]], "expected": [1, 1, 0]},
        {"test_id": 4, "args": [[90, 80, 70]], "expected": [0, 0, 0]},
        {"test_id": 5, "args": [[50]], "expected": [0]},
        {"test_id": 6, "args": [[70, 70, 71]], "expected": [2, 1, 0]},
    ],
    "evaluate_rpn": [
        {"test_id": 1, "args": [["2", "1", "+", "3", "*"]], "expected": 9},
        {"test_id": 2, "args": [["4", "13", "5", "/", "+"]], "expected": 6},
        {
            "test_id": 3,
            "args": [["10", "6", "9", "3", "+", "-11", "*", "/", "*", "17", "+", "5", "+"]],
            "expected": 22,
        },
        {"test_id": 4, "args": [["3", "4", "-"]], "expected": -1},
        {"test_id": 5, "args": [["-7", "2", "/"]], "expected": -3},
        {"test_id": 6, "args": [["42"]], "expected": 42},
    ],
    "min_stack": [
        {
            "test_id": 1,
            "args": [
                ["MinStack", "push", "push", "push", "getMin", "pop", "top", "getMin"],
                [[], [-2], [0], [-3], [], [], [], []],
            ],
            "expected": [None, None, None, None, -3, None, 0, -2],
        },
        {
            "test_id": 2,
            "args": [
                ["MinStack", "push", "push", "push", "getMin", "pop", "getMin"],
                [[], [2], [0], [0], [], [], []],
            ],
            "expected": [None, None, None, None, 0, None, 0],
        },
        {
            "test_id": 3,
            "args": [
                ["MinStack", "push", "push", "getMin", "pop", "getMin", "top"],
                [[], [5], [7], [], [], [], []],
            ],
            "expected": [None, None, None, 5, None, 5, 5],
        },
        {
            "test_id": 4,
            "args": [
                ["MinStack", "push", "push", "push", "pop", "pop", "getMin"],
                [[], [3], [1], [2], [], [], []],
            ],
            "expected": [None, None, None, None, None, None, 3],
        },
    ],
}


def _cases(key: str) -> list[TestCase]:
    return [
        TestCase(test_id=tc["test_id"], args=tc["args"], expected=tc["expected"])
        for tc in TEST_CASES[key]
    ]


PROBLEMS: dict[str, ProblemDefinition] = {
    "valid_parentheses": ProblemDefinition(
        problem_id="valid_parentheses",
        title="Valid Parentheses",
        entrypoint="is_valid",
        test_cases=_cases("valid_parentheses"),
        offline_hint=(
            "When you meet a closing bracket, what must be true about the most recent "
            "unmatched opening bracket, and what should happen if there is none?"
        ),
    ),
    "min_stack": ProblemDefinition(
        problem_id="min_stack",
        title="Min Stack",
        entrypoint="MinStack",
        test_cases=_cases("min_stack"),
        kind="design",
        offline_hint=(
            "After you pop the current minimum, how would your stack know what the "
            "previous minimum was without scanning every element?"
        ),
    ),
    "daily_temperatures": ProblemDefinition(
        problem_id="daily_temperatures",
        title="Daily Temperatures",
        entrypoint="daily_temperatures",
        test_cases=_cases("daily_temperatures"),
        offline_hint=(
            "Which earlier days are still waiting for a warmer day, and in what order "
            "can a new temperature resolve them?"
        ),
    ),
    "evaluate_rpn": ProblemDefinition(
        problem_id="evaluate_rpn",
        title="Evaluate Reverse Polish Notation",
        entrypoint="eval_rpn",
        test_cases=_cases("evaluate_rpn"),
        offline_hint=(
            "When you pop two operands for '-' or '/', which one came first in the "
            "expression, and which way should division round for negative numbers?"
        ),
    ),
}


def normalize_problem_id(problem_id: str) -> str:
    """Normalize slugs like 'valid-parentheses' or 'valid_parentheses' to 'valid_parentheses'."""
    return problem_id.strip().lower().replace("-", "_")


def get_problem(problem_id: str) -> ProblemDefinition | None:
    """Look up a problem definition by slug or ID."""
    norm_id = normalize_problem_id(problem_id)
    return PROBLEMS.get(norm_id)
