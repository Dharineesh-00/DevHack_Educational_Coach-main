import subprocess
import sys
from pathlib import Path

backend_dir = str(Path(__file__).resolve().parent.parent)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from problems.definitions import PROBLEMS, TEST_CASES, get_problem
from services.test_runner import build_test_harness, extract_harness_output


EXPECTED_COUNTS = {
    "Arrays": {"Easy": 2, "Medium": 1, "Hard": 1},
    "Strings": {"Easy": 1, "Medium": 2, "Hard": 1},
    "Linked Lists": {"Easy": 2, "Medium": 1, "Hard": 1},
    "Stacks": {"Easy": 1, "Medium": 2, "Hard": 1},
    "Queues": {"Easy": 1, "Medium": 1, "Hard": 1},
    "Searching and Sorting": {"Easy": 2, "Medium": 1, "Hard": 1},
    "Trees": {"Easy": 1, "Medium": 2, "Hard": 1},
    "Recursion and Backtracking": {"Easy": 1, "Medium": 2, "Hard": 1},
    "Hashing": {"Easy": 2, "Medium": 1, "Hard": 1},
    "Dynamic Programming": {"Easy": 2, "Medium": 2, "Hard": 1},
}

ORIGINAL_PROBLEM_IDS = {
    "valid_parentheses",
    "min_stack",
    "daily_temperatures",
    "evaluate_rpn",
}


def test_catalog_has_all_topics_and_difficulties():
    assert len(PROBLEMS) == 40
    for category, expected_levels in EXPECTED_COUNTS.items():
        for difficulty, expected_count in expected_levels.items():
            actual_count = sum(
                problem.category == category and problem.difficulty == difficulty
                for problem in PROBLEMS.values()
            )
            assert actual_count == expected_count

    assert set(PROBLEMS).issuperset(ORIGINAL_PROBLEM_IDS)
    assert {problem.problem_id for problem in PROBLEMS.values()} == set(PROBLEMS)
    assert all(problem.test_cases for problem in PROBLEMS.values())


def test_original_problem_cases_are_preserved():
    assert [case["test_id"] for case in TEST_CASES["valid_parentheses"]] == [1, 2, 3, 4, 5, 6]
    assert [case["test_id"] for case in TEST_CASES["min_stack"]] == [1, 2, 3, 4]
    assert [case["test_id"] for case in TEST_CASES["daily_temperatures"]] == [1, 2, 3, 4, 5, 6]
    assert [case["test_id"] for case in TEST_CASES["evaluate_rpn"]] == [1, 2, 3, 4, 5, 6]
    for problem_id in ORIGINAL_PROBLEM_IDS:
        assert get_problem(problem_id.replace("_", "-")) is PROBLEMS[problem_id]


def run_catalog_harness(problem_id, code):
    problem = get_problem(problem_id)
    process = subprocess.run(
        [sys.executable, "-c", build_test_harness(code, problem)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert process.returncode == 0, process.stderr
    payload, _ = extract_harness_output(process.stdout)
    assert payload is not None
    assert payload["summary"]["failed"] == 0
    return payload


def test_harness_adapts_linked_list_tree_and_in_place_inputs():
    linked_list_result = run_catalog_harness(
        "reverse-linked-list",
        """
def reverse_list(head):
    previous = None
    while head:
        following = head.next
        head.next = previous
        previous, head = head, following
    return previous
""",
    )
    assert linked_list_result["summary"]["passed"] == 2

    tree_result = run_catalog_harness(
        "count-tree-leaves",
        """
def count_leaves(root):
    if root is None:
        return 0
    if root.left is None and root.right is None:
        return 1
    return count_leaves(root.left) + count_leaves(root.right)
""",
    )
    assert tree_result["summary"]["passed"] == 2

    mutation_result = run_catalog_harness(
        "move-zeroes",
        """
def move_zeroes(nums):
    write = 0
    for value in nums:
        if value != 0:
            nums[write] = value
            write += 1
    nums[write:] = [0] * (len(nums) - write)
""",
    )
    assert mutation_result["summary"]["passed"] == 2


def test_harness_compares_unordered_answers_and_queue_operations():
    grouping_result = run_catalog_harness(
        "group-anagrams",
        """
from collections import defaultdict

def group_anagrams(words):
    groups = defaultdict(list)
    for word in words:
        groups[''.join(sorted(word))].append(word)
    return list(groups.values())
""",
    )
    assert grouping_result["summary"]["passed"] == 2

    queue_result = run_catalog_harness(
        "implement-queue",
        """
class Queue:
    def __init__(self):
        self.values = []

    def enqueue(self, value):
        self.values.append(value)

    def dequeue(self):
        return self.values.pop(0)

    def peek(self):
        return self.values[0]
""",
    )
    assert queue_result["summary"]["passed"] == 2
