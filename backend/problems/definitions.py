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
    category: str = ""
    difficulty: str = ""
    input_adapter: str = "none"
    result_adapter: str = "none"
    output_comparison: str = "exact"
    mutates_argument: int | None = None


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

TEST_CASES.update({
    "sum_of_range": [
        {"test_id": 1, "args": [[3, 1, 4, 1, 5], 1, 3], "expected": 6},
        {"test_id": 2, "args": [[-2, 8, 0], 0, 2], "expected": 6},
    ],
    "move_zeroes": [
        {"test_id": 1, "args": [[0, 1, 0, 3, 12]], "expected": [1, 3, 12, 0, 0]},
        {"test_id": 2, "args": [[4, 0, 5]], "expected": [4, 5, 0]},
    ],
    "longest_increasing_contiguous_run": [
        {"test_id": 1, "args": [[1, 3, 2, 4, 6, 1]], "expected": 3},
        {"test_id": 2, "args": [[5, 4, 3]], "expected": 1},
    ],
    "maximum_sum_submatrix": [
        {"test_id": 1, "args": [[[1, -2, 3], [-4, 5, -6]]], "expected": 5},
        {"test_id": 2, "args": [[[-3, -1], [-2, -4]]], "expected": -1},
    ],
    "count_vowels": [
        {"test_id": 1, "args": ["Education"], "expected": 5},
        {"test_id": 2, "args": ["rhythm"], "expected": 0},
    ],
    "longest_substring_without_repeats": [
        {"test_id": 1, "args": ["abcabcbb"], "expected": 3},
        {"test_id": 2, "args": ["bbbbb"], "expected": 1},
    ],
    "group_anagrams": [
        {
            "test_id": 1,
            "args": [["eat", "tea", "tan", "ate", "nat", "bat"]],
            "expected": [["eat", "tea", "ate"], ["tan", "nat"], ["bat"]],
        },
        {"test_id": 2, "args": [[""]], "expected": [[""]]},
    ],
    "minimum_window_substring": [
        {"test_id": 1, "args": ["ADOBECODEBANC", "ABC"], "expected": "BANC"},
        {"test_id": 2, "args": ["a", "aa"], "expected": ""},
    ],
    "middle_of_linked_list": [
        {"test_id": 1, "args": [[1, 2, 3, 4, 5]], "expected": 3},
        {"test_id": 2, "args": [[1, 2, 3, 4, 5, 6]], "expected": 4},
    ],
    "remove_linked_list_elements": [
        {"test_id": 1, "args": [[1, 2, 6, 3, 4, 5, 6], 6], "expected": [1, 2, 3, 4, 5]},
        {"test_id": 2, "args": [[7, 7], 7], "expected": []},
    ],
    "reverse_linked_list": [
        {"test_id": 1, "args": [[1, 2, 3, 4, 5]], "expected": [5, 4, 3, 2, 1]},
        {"test_id": 2, "args": [[1, 2]], "expected": [2, 1]},
    ],
    "merge_k_sorted_lists": [
        {"test_id": 1, "args": [[[1, 4, 5], [1, 3, 4], [2, 6]]], "expected": [1, 1, 2, 3, 4, 4, 5, 6]},
        {"test_id": 2, "args": [[]], "expected": []},
    ],
    "implement_queue": [
        {
            "test_id": 1,
            "args": [
                ["Queue", "enqueue", "enqueue", "peek", "dequeue", "peek"],
                [[], [4], [9], [], [], []],
            ],
            "expected": [None, None, None, 4, 4, 9],
        },
        {
            "test_id": 2,
            "args": [["Queue", "enqueue", "dequeue"], [[], [-1], []]],
            "expected": [None, None, -1],
        },
    ],
    "first_non_repeating_stream": [
        {"test_id": 1, "args": ["aabc"], "expected": ["a", "#", "b", "b"]},
        {"test_id": 2, "args": ["zz"], "expected": ["z", "#"]},
    ],
    "sliding_window_maximum": [
        {"test_id": 1, "args": [[1, 3, -1, -3, 5, 3, 6, 7], 3], "expected": [3, 3, 5, 5, 6, 7]},
        {"test_id": 2, "args": [[4, 2, 12], 1], "expected": [4, 2, 12]},
    ],
    "task_scheduler": [
        {"test_id": 1, "args": [["A", "A", "A", "B", "B", "B"], 2], "expected": 8},
        {"test_id": 2, "args": [["A", "A", "A", "B", "B", "B"], 0], "expected": 6},
        {"test_id": 3, "args": [["A", "A", "A", "A", "A", "A", "B", "C", "D", "E", "F", "G"], 2], "expected": 16},
    ],
    "binary_search": [
        {"test_id": 1, "args": [[-5, 0, 4, 9], 4], "expected": 2},
        {"test_id": 2, "args": [[1, 3, 7], 2], "expected": -1},
    ],
    "merge_sorted_arrays": [
        {"test_id": 1, "args": [[1, 3, 7], [2, 4, 8]], "expected": [1, 2, 3, 4, 7, 8]},
        {"test_id": 2, "args": [[2, 2], [2, 5]], "expected": [2, 2, 2, 5]},
    ],
    "sort_colors": [
        {"test_id": 1, "args": [[2, 0, 2, 1, 1, 0]], "expected": [0, 0, 1, 1, 2, 2]},
        {"test_id": 2, "args": [[2, 0, 1]], "expected": [0, 1, 2]},
    ],
    "median_of_two_sorted_arrays": [
        {"test_id": 1, "args": [[1, 3], [2]], "expected": 2.0},
        {"test_id": 2, "args": [[1, 2], [3, 4]], "expected": 2.5},
    ],
    "count_tree_leaves": [
        {"test_id": 1, "args": [[1, 2, 3, 4, 5]], "expected": 3},
        {"test_id": 2, "args": [[]], "expected": 0},
    ],
    "level_order_traversal": [
        {"test_id": 1, "args": [[3, 9, 20, None, None, 15, 7]], "expected": [[3], [9, 20], [15, 7]]},
        {"test_id": 2, "args": [[1]], "expected": [[1]]},
    ],
    "validate_binary_search_tree": [
        {"test_id": 1, "args": [[2, 1, 3]], "expected": True},
        {"test_id": 2, "args": [[5, 1, 4, None, None, 3, 6]], "expected": False},
    ],
    "binary_tree_maximum_path_sum": [
        {"test_id": 1, "args": [[1, 2, 3]], "expected": 6},
        {"test_id": 2, "args": [[-10, 9, 20, None, None, 15, 7]], "expected": 42},
    ],
    "power_of_integer": [
        {"test_id": 1, "args": [3, 4], "expected": 81},
        {"test_id": 2, "args": [-2, 5], "expected": -32},
    ],
    "generate_parentheses": [
        {"test_id": 1, "args": [2], "expected": ["(())", "()()"]},
        {"test_id": 2, "args": [1], "expected": ["()"]},
    ],
    "combination_sum": [
        {"test_id": 1, "args": [[2, 3, 6, 7], 7], "expected": [[2, 2, 3], [7]]},
        {"test_id": 2, "args": [[2, 3, 5], 8], "expected": [[2, 2, 2, 2], [2, 3, 3], [3, 5]]},
    ],
    "n_queens": [
        {"test_id": 1, "args": [4], "expected": 2},
        {"test_id": 2, "args": [1], "expected": 1},
    ],
    "first_repeated_value": [
        {"test_id": 1, "args": [[2, 5, 1, 5, 2]], "expected": 5},
        {"test_id": 2, "args": [[1, 2, 3]], "expected": None},
    ],
    "intersection_of_arrays": [
        {"test_id": 1, "args": [[1, 2, 2, 1], [2, 2]], "expected": [2]},
        {"test_id": 2, "args": [[4, 9, 5], [9, 4, 9, 8, 4]], "expected": [4, 9]},
    ],
    "top_k_frequent_elements": [
        {"test_id": 1, "args": [[1, 1, 1, 2, 2, 3], 2], "expected": [1, 2]},
        {"test_id": 2, "args": [[4, 4, 5], 1], "expected": [4]},
    ],
    "longest_consecutive_sequence": [
        {"test_id": 1, "args": [[100, 4, 200, 1, 3, 2]], "expected": 4},
        {"test_id": 2, "args": [[0, 0, -1]], "expected": 2},
    ],
    "climbing_stairs": [
        {"test_id": 1, "args": [2], "expected": 2},
        {"test_id": 2, "args": [5], "expected": 8},
    ],
    "maximum_subarray": [
        {"test_id": 1, "args": [[-2, 1, -3, 4, -1, 2, 1, -5, 4]], "expected": 6},
        {"test_id": 2, "args": [[5, 4, -1, 7, 8]], "expected": 23},
    ],
    "house_robber": [
        {"test_id": 1, "args": [[1, 2, 3, 1]], "expected": 4},
        {"test_id": 2, "args": [[2, 7, 9, 3, 1]], "expected": 12},
    ],
    "coin_change": [
        {"test_id": 1, "args": [[1, 2, 5], 11], "expected": 3},
        {"test_id": 2, "args": [[2], 3], "expected": -1},
    ],
    "edit_distance": [
        {"test_id": 1, "args": ["horse", "ros"], "expected": 3},
        {"test_id": 2, "args": ["intention", "execution"], "expected": 5},
    ],
})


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
        category="Stacks",
        difficulty="Easy",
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
        category="Stacks",
        difficulty="Medium",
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
        category="Stacks",
        difficulty="Medium",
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
        category="Stacks",
        difficulty="Hard",
        offline_hint=(
            "When you pop two operands for '-' or '/', which one came first in the "
            "expression, and which way should division round for negative numbers?"
        ),
    ),
}

_NEW_PROBLEM_METADATA: dict[str, dict[str, Any]] = {
    "sum_of_range": {"title": "Sum of a Range", "entrypoint": "sum_range", "category": "Arrays", "difficulty": "Easy"},
    "move_zeroes": {"title": "Move Zeroes", "entrypoint": "move_zeroes", "category": "Arrays", "difficulty": "Easy", "mutates_argument": 0},
    "longest_increasing_contiguous_run": {"title": "Longest Increasing Contiguous Run", "entrypoint": "longest_increasing_run", "category": "Arrays", "difficulty": "Medium"},
    "maximum_sum_submatrix": {"title": "Maximum Sum Submatrix", "entrypoint": "max_sum_submatrix", "category": "Arrays", "difficulty": "Hard"},
    "count_vowels": {"title": "Count Vowels", "entrypoint": "count_vowels", "category": "Strings", "difficulty": "Easy"},
    "longest_substring_without_repeats": {"title": "Longest Substring Without Repeats", "entrypoint": "longest_unique_substring", "category": "Strings", "difficulty": "Medium"},
    "group_anagrams": {"title": "Group Anagrams", "entrypoint": "group_anagrams", "category": "Strings", "difficulty": "Medium", "output_comparison": "unordered_nested"},
    "minimum_window_substring": {"title": "Minimum Window Substring", "entrypoint": "min_window", "category": "Strings", "difficulty": "Hard"},
    "middle_of_linked_list": {"title": "Middle of a Linked List", "entrypoint": "middle_value", "category": "Linked Lists", "difficulty": "Easy", "input_adapter": "linked_list", "result_adapter": "node_value"},
    "remove_linked_list_elements": {"title": "Remove Linked List Elements", "entrypoint": "remove_elements", "category": "Linked Lists", "difficulty": "Easy", "input_adapter": "linked_list", "result_adapter": "linked_list"},
    "reverse_linked_list": {"title": "Reverse Linked List", "entrypoint": "reverse_list", "category": "Linked Lists", "difficulty": "Medium", "input_adapter": "linked_list", "result_adapter": "linked_list"},
    "merge_k_sorted_lists": {"title": "Merge K Sorted Lists", "entrypoint": "merge_k_lists", "category": "Linked Lists", "difficulty": "Hard", "input_adapter": "linked_lists", "result_adapter": "linked_list"},
    "implement_queue": {"title": "Implement a Queue", "entrypoint": "Queue", "category": "Queues", "difficulty": "Easy", "kind": "design"},
    "first_non_repeating_stream": {"title": "First Non-Repeating Character in a Stream", "entrypoint": "first_non_repeating", "category": "Queues", "difficulty": "Medium"},
    "sliding_window_maximum": {"title": "Sliding Window Maximum", "entrypoint": "max_sliding_window", "category": "Queues", "difficulty": "Hard"},
    "task_scheduler": {"title": "Task Scheduler", "entrypoint": "least_interval", "category": "Queues", "difficulty": "Medium"},
    "binary_search": {"title": "Binary Search", "entrypoint": "binary_search", "category": "Searching and Sorting", "difficulty": "Easy"},
    "merge_sorted_arrays": {"title": "Merge Sorted Arrays", "entrypoint": "merge_sorted", "category": "Searching and Sorting", "difficulty": "Easy"},
    "sort_colors": {"title": "Sort Three Values", "entrypoint": "sort_three_values", "category": "Searching and Sorting", "difficulty": "Medium", "mutates_argument": 0},
    "median_of_two_sorted_arrays": {"title": "Median of Two Sorted Arrays", "entrypoint": "median_two_sorted", "category": "Searching and Sorting", "difficulty": "Hard"},
    "count_tree_leaves": {"title": "Count Tree Leaves", "entrypoint": "count_leaves", "category": "Trees", "difficulty": "Easy", "input_adapter": "tree"},
    "level_order_traversal": {"title": "Binary Tree Level Order Traversal", "entrypoint": "level_order", "category": "Trees", "difficulty": "Medium", "input_adapter": "tree"},
    "validate_binary_search_tree": {"title": "Validate a Binary Search Tree", "entrypoint": "is_valid_bst", "category": "Trees", "difficulty": "Medium", "input_adapter": "tree"},
    "binary_tree_maximum_path_sum": {"title": "Binary Tree Maximum Path Sum", "entrypoint": "max_path_sum", "category": "Trees", "difficulty": "Hard", "input_adapter": "tree"},
    "power_of_integer": {"title": "Power of an Integer", "entrypoint": "integer_power", "category": "Recursion and Backtracking", "difficulty": "Easy"},
    "generate_parentheses": {"title": "Generate Parentheses", "entrypoint": "generate_parentheses", "category": "Recursion and Backtracking", "difficulty": "Medium", "output_comparison": "unordered"},
    "combination_sum": {"title": "Combination Sum", "entrypoint": "combination_sum", "category": "Recursion and Backtracking", "difficulty": "Medium", "output_comparison": "unordered_nested"},
    "n_queens": {"title": "N-Queens", "entrypoint": "count_n_queens", "category": "Recursion and Backtracking", "difficulty": "Hard"},
    "first_repeated_value": {"title": "First Repeated Value", "entrypoint": "first_repeated", "category": "Hashing", "difficulty": "Easy"},
    "intersection_of_arrays": {"title": "Intersection of Two Arrays", "entrypoint": "intersection", "category": "Hashing", "difficulty": "Easy", "output_comparison": "unordered"},
    "top_k_frequent_elements": {"title": "Top K Frequent Elements", "entrypoint": "top_k_frequent", "category": "Hashing", "difficulty": "Medium", "output_comparison": "unordered"},
    "longest_consecutive_sequence": {"title": "Longest Consecutive Sequence", "entrypoint": "longest_consecutive", "category": "Hashing", "difficulty": "Hard"},
    "climbing_stairs": {"title": "Climbing Stairs", "entrypoint": "climb_stairs", "category": "Dynamic Programming", "difficulty": "Easy"},
    "maximum_subarray": {"title": "Maximum Subarray", "entrypoint": "max_subarray", "category": "Dynamic Programming", "difficulty": "Easy"},
    "house_robber": {"title": "House Robber", "entrypoint": "rob", "category": "Dynamic Programming", "difficulty": "Medium"},
    "coin_change": {"title": "Coin Change", "entrypoint": "coin_change", "category": "Dynamic Programming", "difficulty": "Medium"},
    "edit_distance": {"title": "Edit Distance", "entrypoint": "edit_distance", "category": "Dynamic Programming", "difficulty": "Hard"},
}

PROBLEMS.update({
    problem_id: ProblemDefinition(
        problem_id=problem_id,
        test_cases=_cases(problem_id),
        **metadata,
    )
    for problem_id, metadata in _NEW_PROBLEM_METADATA.items()
})


def normalize_problem_id(problem_id: str) -> str:
    """Normalize slugs like 'valid-parentheses' or 'valid_parentheses' to 'valid_parentheses'."""
    return problem_id.strip().lower().replace("-", "_")


def get_problem(problem_id: str) -> ProblemDefinition | None:
    """Look up a problem definition by slug or ID."""
    norm_id = normalize_problem_id(problem_id)
    return PROBLEMS.get(norm_id)
