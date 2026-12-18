export const CATEGORIES = [
  'Arrays',
  'Strings',
  'Linked Lists',
  'Stacks',
  'Queues',
  'Searching and Sorting',
  'Trees',
  'Recursion and Backtracking',
  'Hashing',
  'Dynamic Programming',
]

export const PROBLEMS = [
  {
    id: 1,
    slug: 'valid-parentheses',
    title: 'Valid Parentheses',
    category: 'Stacks',
    difficulty: 'Easy',
    description:
      'Given a string s containing just the characters \'(\', \')\', \'{\', \'}\', \'[\' and \']\', determine if the input string is valid.\n\nA string is valid if:\n• Every open bracket is closed by the same type of bracket.\n• Open brackets are closed in the correct order.\n• Every close bracket has a corresponding open bracket.',
    constraints: '1 <= s.length <= 10^4. s contains only the characters ()[]{}.',
    examples: [
      { input: 's = "()"', output: 'True' },
      { input: 's = "()[]{}"', output: 'True' },
      { input: 's = "(]"', output: 'False' },
    ],
    hints: ['Keep unmatched opening brackets in a stack.', 'When a closing bracket appears, it must match the most recent opening bracket.'],
    starterCode: `def is_valid(s: str) -> bool:
    # Hint: use a stack to track open brackets
    pass
`,
  },
  {
    id: 2,
    slug: 'min-stack',
    title: 'Min Stack',
    category: 'Stacks',
    difficulty: 'Medium',
    description:
      'Design a stack that supports push, pop, top, and retrieving the minimum element in constant time O(1).\n\nImplement the MinStack class:\n• MinStack() — initializes the stack object.\n• push(val) — pushes val onto the stack.\n• pop() — removes the top element.\n• top() — gets the top element.\n• getMin() — retrieves the minimum element.',
    constraints: 'Methods are called at most 30,000 times. -2^31 <= val <= 2^31 - 1. pop, top, and getMin are called only on a non-empty stack.',
    examples: [
      { input: 'push(-2), push(0), push(-3)\ngetMin()', output: '-3' },
      { input: 'pop()\ntop()', output: '0' },
      { input: 'getMin()', output: '-2' },
    ],
    hints: ['Store enough information to recover the minimum after a pop.', 'A second stack can track the minimum value at each depth.'],
    starterCode: `class MinStack:
    def __init__(self):
        # Hint: maintain a second stack for minimums
        pass

    def push(self, val: int) -> None:
        pass

    def pop(self) -> None:
        pass

    def top(self) -> int:
        pass

    def getMin(self) -> int:
        pass
`,
  },
  {
    id: 3,
    slug: 'daily-temperatures',
    title: 'Daily Temperatures',
    category: 'Stacks',
    difficulty: 'Medium',
    description:
      'Given an array of integers temperatures representing daily temperatures, return an array answer such that answer[i] is the number of days you have to wait after the i-th day to get a warmer temperature.\n\nIf there is no future day with a warmer temperature, answer[i] = 0.',
    constraints: '1 <= temperatures.length <= 10^5. 30 <= temperatures[i] <= 100.',
    examples: [
      { input: 'temperatures = [73,74,75,71,69,72,76,73]', output: '[1,1,4,2,1,1,0,0]' },
      { input: 'temperatures = [30,40,50,60]', output: '[1,1,1,0]' },
      { input: 'temperatures = [30,60,90]', output: '[1,1,0]' },
    ],
    hints: ['Process temperatures from left to right while keeping unresolved days.', 'Use a decreasing stack of indices and resolve its top when a warmer day arrives.'],
    starterCode: `def daily_temperatures(temperatures: list[int]) -> list[int]:
    # Hint: use a monotonic decreasing stack of indices
    pass
`,
  },
  {
    id: 4,
    slug: 'evaluate-rpn',
    title: 'Evaluate Reverse Polish Notation',
    category: 'Stacks',
    difficulty: 'Hard',
    description:
      'Evaluate the value of an arithmetic expression in Reverse Polish Notation (RPN).\n\nValid operators are +, -, *, and /. Each operand may be an integer or another expression.\n\nNote: Division truncates toward zero.',
    constraints: '1 <= tokens.length <= 10^4. tokens[i] is an integer or one of +, -, *, /. Division truncates toward zero and never divides by zero.',
    examples: [
      { input: 'tokens = ["2","1","+","3","*"]', output: '9' },
      { input: 'tokens = ["4","13","5","/","+"]', output: '6' },
      { input: 'tokens = ["10","6","9","3","+","-11","*","/","*","17","+","5","+"]', output: '22' },
    ],
    hints: ['Operands are encountered before the operator that combines them.', 'When reading an operator, pop the right operand first, then the left operand.'],
    starterCode: `def eval_rpn(tokens: list[str]) -> int:
    # Hint: push operands; on operator, pop two values and push result
    pass
`,
  },
  {
    id: 5,
    slug: 'sum-of-range',
    title: 'Sum of a Range',
    category: 'Arrays',
    difficulty: 'Easy',
    description: 'Given an integer array and two indices left and right, return the sum of all elements from left through right, inclusive.',
    constraints: '1 <= len(nums) <= 10^4. 0 <= left <= right < len(nums). -10^4 <= nums[i] <= 10^4.',
    examples: [
      { input: 'nums = [3, 1, 4, 1, 5], left = 1, right = 3', output: '6' },
      { input: 'nums = [-2, 8, 0], left = 0, right = 2', output: '6' },
    ],
    hints: ['Visit each element in the requested inclusive interval.', 'Keep a running total as you move from left to right.'],
    starterCode: `def sum_range(nums: list[int], left: int, right: int) -> int:
    pass
`,
  },
  {
    id: 6,
    slug: 'move-zeroes',
    title: 'Move Zeroes',
    category: 'Arrays',
    difficulty: 'Easy',
    description: 'Move every zero in nums to the end while preserving the relative order of nonzero elements. Modify the list in place.',
    constraints: '1 <= len(nums) <= 10^4. -2^31 <= nums[i] <= 2^31 - 1.',
    examples: [
      { input: 'nums = [0, 1, 0, 3, 12]', output: '[1, 3, 12, 0, 0]' },
      { input: 'nums = [4, 0, 5]', output: '[4, 5, 0]' },
    ],
    hints: ['Separate the task into placing nonzero values and filling the remaining positions.', 'Use a write index for the next nonzero value, then fill the suffix with zeros.'],
    starterCode: `def move_zeroes(nums: list[int]) -> None:
    pass
`,
  },
  {
    id: 7,
    slug: 'longest-increasing-contiguous-run',
    title: 'Longest Increasing Contiguous Run',
    category: 'Arrays',
    difficulty: 'Medium',
    description: 'Return the length of the longest contiguous segment of nums whose values are strictly increasing.',
    constraints: '1 <= len(nums) <= 10^5. -10^9 <= nums[i] <= 10^9.',
    examples: [
      { input: 'nums = [1, 3, 2, 4, 6, 1]', output: '3' },
      { input: 'nums = [5, 4, 3]', output: '1' },
    ],
    hints: ['A run ends whenever the current value is not greater than its predecessor.', 'Track the current run length and the best length seen so far in one pass.'],
    starterCode: `def longest_increasing_run(nums: list[int]) -> int:
    pass
`,
  },
  {
    id: 8,
    slug: 'maximum-sum-submatrix',
    title: 'Maximum Sum Submatrix',
    category: 'Arrays',
    difficulty: 'Hard',
    description: 'Given a rectangular matrix of integers, return the largest possible sum of any non-empty rectangular submatrix.',
    constraints: '1 <= rows, cols <= 100. -10^4 <= matrix[r][c] <= 10^4.',
    examples: [
      { input: 'matrix = [[1, -2, 3], [-4, 5, -6]]', output: '5' },
      { input: 'matrix = [[-3, -1], [-2, -4]]', output: '-1' },
    ],
    hints: ['Fix a pair of row boundaries and compress the values between them into a one-dimensional array.', 'For each compressed array, find its maximum subarray sum; choose the smaller matrix dimension for the boundary pairs.'],
    starterCode: `def max_sum_submatrix(matrix: list[list[int]]) -> int:
    pass
`,
  },
  {
    id: 9,
    slug: 'count-vowels',
    title: 'Count Vowels',
    category: 'Strings',
    difficulty: 'Easy',
    description: 'Return the number of English vowels (a, e, i, o, u) in the string, counting uppercase and lowercase letters alike.',
    constraints: '0 <= len(text) <= 10^5. text contains English letters and spaces.',
    examples: [
      { input: 'text = "Education"', output: '5' },
      { input: 'text = "rhythm"', output: '0' },
    ],
    hints: ['Decide whether each character belongs to the vowel set.', 'Normalize the character case before checking membership.'],
    starterCode: `def count_vowels(text: str) -> int:
    pass
`,
  },
  {
    id: 10,
    slug: 'longest-substring-without-repeats',
    title: 'Longest Substring Without Repeats',
    category: 'Strings',
    difficulty: 'Medium',
    description: 'Return the length of the longest substring of s that contains no repeated characters.',
    constraints: '0 <= len(s) <= 5 * 10^4. s contains English letters, digits, symbols, and spaces.',
    examples: [
      { input: 's = "abcabcbb"', output: '3' },
      { input: 's = "bbbbb"', output: '1' },
    ],
    hints: ['Maintain a window in which every character occurs at most once.', 'When a repeated character enters, move the left edge past its previous position.'],
    starterCode: `def longest_unique_substring(s: str) -> int:
    pass
`,
  },
  {
    id: 11,
    slug: 'group-anagrams',
    title: 'Group Anagrams',
    category: 'Strings',
    difficulty: 'Medium',
    description: 'Group the words that are anagrams of one another. Return a list of groups; the order of groups and words does not matter.',
    constraints: '1 <= len(words) <= 10^4. 0 <= len(words[i]) <= 100. words contain lowercase English letters.',
    examples: [
      { input: 'words = ["eat", "tea", "tan", "ate", "nat", "bat"]', output: '[["eat","tea","ate"],["tan","nat"],["bat"]]' },
      { input: 'words = [""]', output: '[[""]]' },
    ],
    hints: ['Anagrams share the same character counts.', 'Use a canonical signature such as a 26-letter frequency tuple as a dictionary key.'],
    starterCode: `def group_anagrams(words: list[str]) -> list[list[str]]:
    pass
`,
  },
  {
    id: 12,
    slug: 'minimum-window-substring',
    title: 'Minimum Window Substring',
    category: 'Strings',
    difficulty: 'Hard',
    description: 'Given strings s and t, return the shortest substring of s that contains every character of t with the required multiplicity. Return an empty string if no such window exists.',
    constraints: '1 <= len(s), len(t) <= 10^5. s and t contain uppercase and lowercase English letters.',
    examples: [
      { input: 's = "ADOBECODEBANC", t = "ABC"', output: '"BANC"' },
      { input: 's = "a", t = "aa"', output: '""' },
    ],
    hints: ['Track how many copies of each character the target requires.', 'Expand a sliding window until it covers the target, then shrink it while coverage remains valid.'],
    starterCode: `def min_window(s: str, t: str) -> str:
    pass
`,
  },
  {
    id: 13,
    slug: 'middle-of-linked-list',
    title: 'Middle of a Linked List',
    category: 'Linked Lists',
    difficulty: 'Easy',
    description: 'Return the value at the middle node of a singly linked list. If the list has an even number of nodes, return the second middle value.',
    constraints: '1 <= number of nodes <= 100. -1000 <= node.val <= 1000.',
    examples: [
      { input: 'head = [1, 2, 3, 4, 5]', output: '3' },
      { input: 'head = [1, 2, 3, 4, 5, 6]', output: '4' },
    ],
    hints: ['A slow pointer can advance one node at a time.', 'Advance a fast pointer twice as quickly; when it ends, slow is at the required middle.'],
    starterCode: `def middle_value(head) -> int:
    pass
`,
  },
  {
    id: 14,
    slug: 'remove-linked-list-elements',
    title: 'Remove Linked List Elements',
    category: 'Linked Lists',
    difficulty: 'Easy',
    description: 'Remove every node whose value equals target from a singly linked list, and return the new head.',
    constraints: '0 <= number of nodes <= 10^4. -100 <= node.val, target <= 100.',
    examples: [
      { input: 'head = [1, 2, 6, 3, 4, 5, 6], target = 6', output: '[1, 2, 3, 4, 5]' },
      { input: 'head = [7, 7], target = 7', output: '[]' },
    ],
    hints: ['The head may need to be removed, so consider a temporary node before it.', 'Walk through the list and link around each matching node.'],
    starterCode: `def remove_elements(head, target: int):
    pass
`,
  },
  {
    id: 15,
    slug: 'reverse-linked-list',
    title: 'Reverse Linked List',
    category: 'Linked Lists',
    difficulty: 'Medium',
    description: 'Reverse a singly linked list and return the new head.',
    constraints: '0 <= number of nodes <= 5000. -5000 <= node.val <= 5000.',
    examples: [
      { input: 'head = [1, 2, 3, 4, 5]', output: '[5, 4, 3, 2, 1]' },
      { input: 'head = [1, 2]', output: '[2, 1]' },
    ],
    hints: ['Each node must point to its previous node instead of its next node.', 'Keep track of the previous and next nodes before changing a link.'],
    starterCode: `def reverse_list(head):
    pass
`,
  },
  {
    id: 16,
    slug: 'merge-k-sorted-lists',
    title: 'Merge K Sorted Lists',
    category: 'Linked Lists',
    difficulty: 'Hard',
    description: 'Given k sorted singly linked lists, merge them into one sorted list and return its head.',
    constraints: '0 <= k <= 10^4. The total number of nodes is at most 10^5. -10^4 <= node.val <= 10^4.',
    examples: [
      { input: 'lists = [[1, 4, 5], [1, 3, 4], [2, 6]]', output: '[1, 1, 2, 3, 4, 4, 5, 6]' },
      { input: 'lists = []', output: '[]' },
    ],
    hints: ['At every step, the smallest current list head is the next output node.', 'A min-heap of list heads keeps that choice efficient as nodes are consumed.'],
    starterCode: `def merge_k_lists(lists):
    pass
`,
  },
  {
    id: 17,
    slug: 'implement-queue',
    title: 'Implement a Queue',
    category: 'Queues',
    difficulty: 'Easy',
    description: 'Implement a queue with enqueue, dequeue, and peek operations. dequeue and peek are called only when the queue is non-empty.',
    constraints: 'At most 10^4 operations are performed. Values are integers.',
    examples: [
      { input: 'enqueue(4), enqueue(9), peek(), dequeue(), peek()', output: '4, 4, 9' },
      { input: 'enqueue(-1), dequeue()', output: '-1' },
    ],
    hints: ['A queue removes items in the same order they were added.', 'Track the front separately from the end so operations do not require shifting every element.'],
    starterCode: `class Queue:
    def __init__(self):
        pass

    def enqueue(self, value: int) -> None:
        pass

    def dequeue(self) -> int:
        pass

    def peek(self) -> int:
        pass
`,
  },
  {
    id: 18,
    slug: 'first-non-repeating-stream',
    title: 'First Non-Repeating Character in a Stream',
    category: 'Queues',
    difficulty: 'Medium',
    description: 'Process the characters of a lowercase string from left to right. After each character arrives, return the first character seen exactly once so far, or "#" if none exists.',
    constraints: '1 <= len(stream) <= 10^5. stream contains lowercase English letters.',
    examples: [
      { input: 'stream = "aabc"', output: '["a", "#", "b", "b"]' },
      { input: 'stream = "zz"', output: '["z", "#"]' },
    ],
    hints: ['You need both arrival order and the number of times each character has appeared.', 'Keep candidates in a queue and discard its front while that character is repeated.'],
    starterCode: `def first_non_repeating(stream: str) -> list[str]:
    pass
`,
  },
  {
    id: 19,
    slug: 'sliding-window-maximum',
    title: 'Sliding Window Maximum',
    category: 'Queues',
    difficulty: 'Hard',
    description: 'Given nums and a window size k, return the maximum value in each contiguous window as it moves from left to right.',
    constraints: '1 <= len(nums) <= 10^5. 1 <= k <= len(nums). -10^4 <= nums[i] <= 10^4.',
    examples: [
      { input: 'nums = [1, 3, -1, -3, 5, 3, 6, 7], k = 3', output: '[3, 3, 5, 5, 6, 7]' },
      { input: 'nums = [4, 2, 12], k = 1', output: '[4, 2, 12]' },
    ],
    hints: ['Keep candidate indices in decreasing order of their values.', 'Remove indices that leave the window and smaller candidates dominated by the newest value.'],
    starterCode: `def max_sliding_window(nums: list[int], k: int) -> list[int]:
    pass
`,
  },
  {
    id: 20,
    slug: 'binary-search',
    title: 'Binary Search',
    category: 'Searching and Sorting',
    difficulty: 'Easy',
    description: 'Given a sorted array of distinct integers and a target, return its index or -1 if the target is absent.',
    constraints: '1 <= len(nums) <= 10^4. -10^4 <= nums[i], target <= 10^4. nums is strictly increasing.',
    examples: [
      { input: 'nums = [-5, 0, 4, 9], target = 4', output: '2' },
      { input: 'nums = [1, 3, 7], target = 2', output: '-1' },
    ],
    hints: ['Compare the target to the middle element of the remaining range.', 'After each comparison, discard the half that cannot contain the target.'],
    starterCode: `def binary_search(nums: list[int], target: int) -> int:
    pass
`,
  },
  {
    id: 21,
    slug: 'merge-sorted-arrays',
    title: 'Merge Sorted Arrays',
    category: 'Searching and Sorting',
    difficulty: 'Easy',
    description: 'Return a new sorted list containing all values from the two non-decreasing input arrays.',
    constraints: '0 <= len(a), len(b) <= 10^4. -10^6 <= values <= 10^6. At least one input is non-empty.',
    examples: [
      { input: 'a = [1, 3, 7], b = [2, 4, 8]', output: '[1, 2, 3, 4, 7, 8]' },
      { input: 'a = [2, 2], b = [2, 5]', output: '[2, 2, 2, 5]' },
    ],
    hints: ['The smallest remaining value must be at one of the two array fronts.', 'Use two indices and append the smaller current value, then append any remaining suffix.'],
    starterCode: `def merge_sorted(a: list[int], b: list[int]) -> list[int]:
    pass
`,
  },
  {
    id: 22,
    slug: 'sort-colors',
    title: 'Sort Three Values',
    category: 'Searching and Sorting',
    difficulty: 'Medium',
    description: 'Sort nums in place. Every value is 0, 1, or 2, and the final order must group equal values together.',
    constraints: '1 <= len(nums) <= 300. nums[i] is 0, 1, or 2.',
    examples: [
      { input: 'nums = [2, 0, 2, 1, 1, 0]', output: '[0, 0, 1, 1, 2, 2]' },
      { input: 'nums = [2, 0, 1]', output: '[0, 1, 2]' },
    ],
    hints: ['Maintain regions for values already placed at the beginning and end.', 'Use three pointers to partition the list in a single pass.'],
    starterCode: `def sort_three_values(nums: list[int]) -> None:
    pass
`,
  },
  {
    id: 23,
    slug: 'median-of-two-sorted-arrays',
    title: 'Median of Two Sorted Arrays',
    category: 'Searching and Sorting',
    difficulty: 'Hard',
    description: 'Given two sorted arrays, return the median of the combined sorted values without fully merging them.',
    constraints: '0 <= len(a), len(b) <= 10^5. 1 <= len(a) + len(b) <= 2 * 10^5. Values are within signed 32-bit range.',
    examples: [
      { input: 'a = [1, 3], b = [2]', output: '2.0' },
      { input: 'a = [1, 2], b = [3, 4]', output: '2.5' },
    ],
    hints: ['A valid partition puts half the combined elements on its left, with left values no greater than right values.', 'Binary-search the partition in the shorter array to achieve logarithmic time.'],
    starterCode: `def median_two_sorted(a: list[int], b: list[int]) -> float:
    pass
`,
  },
  {
    id: 24,
    slug: 'count-tree-leaves',
    title: 'Count Tree Leaves',
    category: 'Trees',
    difficulty: 'Easy',
    description: 'Given the root of a binary tree, return the number of leaf nodes. A leaf has no left or right child.',
    constraints: '0 <= number of nodes <= 10^4. -10^5 <= node.val <= 10^5.',
    examples: [
      { input: 'root = [1, 2, 3, 4, 5]', output: '3' },
      { input: 'root = []', output: '0' },
    ],
    hints: ['An empty tree contributes no leaves.', 'A node with no children contributes one; otherwise combine the counts from its children.'],
    starterCode: `def count_leaves(root) -> int:
    pass
`,
  },
  {
    id: 25,
    slug: 'level-order-traversal',
    title: 'Binary Tree Level Order Traversal',
    category: 'Trees',
    difficulty: 'Medium',
    description: 'Return the values of a binary tree grouped by depth, from the root level downward and left to right within each level.',
    constraints: '0 <= number of nodes <= 2000. -1000 <= node.val <= 1000.',
    examples: [
      { input: 'root = [3, 9, 20, null, null, 15, 7]', output: '[[3], [9, 20], [15, 7]]' },
      { input: 'root = [1]', output: '[[1]]' },
    ],
    hints: ['Nodes at the same depth should be collected before moving to the next depth.', 'Use a queue and process exactly the number of nodes currently in it for each level.'],
    starterCode: `def level_order(root) -> list[list[int]]:
    pass
`,
  },
  {
    id: 26,
    slug: 'validate-binary-search-tree',
    title: 'Validate a Binary Search Tree',
    category: 'Trees',
    difficulty: 'Medium',
    description: 'Return whether a binary tree satisfies the strict binary search tree ordering at every node.',
    constraints: '1 <= number of nodes <= 10^4. -2^31 <= node.val <= 2^31 - 1.',
    examples: [
      { input: 'root = [2, 1, 3]', output: 'True' },
      { input: 'root = [5, 1, 4, null, null, 3, 6]', output: 'False' },
    ],
    hints: ['Each node is constrained by all its ancestors, not only its direct children.', 'Carry an allowed lower and upper bound as you traverse the tree.'],
    starterCode: `def is_valid_bst(root) -> bool:
    pass
`,
  },
  {
    id: 27,
    slug: 'binary-tree-maximum-path-sum',
    title: 'Binary Tree Maximum Path Sum',
    category: 'Trees',
    difficulty: 'Hard',
    description: 'Return the maximum sum of values along any non-empty path in a binary tree. A path may start and end at any nodes but cannot visit a node more than once.',
    constraints: '1 <= number of nodes <= 3 * 10^4. -1000 <= node.val <= 1000.',
    examples: [
      { input: 'root = [1, 2, 3]', output: '6' },
      { input: 'root = [-10, 9, 20, null, null, 15, 7]', output: '42' },
    ],
    hints: ['A path passing through a node can use contributions from both child subtrees.', 'For a parent, return only the best one-sided downward contribution; separately update the global best through each node.'],
    starterCode: `def max_path_sum(root) -> int:
    pass
`,
  },
  {
    id: 28,
    slug: 'power-of-integer',
    title: 'Power of an Integer',
    category: 'Recursion and Backtracking',
    difficulty: 'Easy',
    description: 'Compute base raised to a non-negative integer exponent using a recursive divide-and-conquer method.',
    constraints: '-100 <= base <= 100. 0 <= exponent <= 30. The result fits in a 64-bit signed integer.',
    examples: [
      { input: 'base = 3, exponent = 4', output: '81' },
      { input: 'base = -2, exponent = 5', output: '-32' },
    ],
    hints: ['The exponent zero has a fixed result.', 'Compute the half power once, then square it; handle odd exponents with one extra base factor.'],
    starterCode: `def integer_power(base: int, exponent: int) -> int:
    pass
`,
  },
  {
    id: 29,
    slug: 'generate-parentheses',
    title: 'Generate Parentheses',
    category: 'Recursion and Backtracking',
    difficulty: 'Medium',
    description: 'Return all strings containing n pairs of parentheses that are balanced and properly nested.',
    constraints: '1 <= n <= 8.',
    examples: [
      { input: 'n = 2', output: '["(())", "()()"]' },
      { input: 'n = 3', output: '["((()))", "(()())", "(())()", "()(())", "()()()"]' },
    ],
    hints: ['Add an opening parenthesis while fewer than n have been used.', 'Add a closing parenthesis only when it would not outnumber the openings.'],
    starterCode: `def generate_parentheses(n: int) -> list[str]:
    pass
`,
  },
  {
    id: 30,
    slug: 'combination-sum',
    title: 'Combination Sum',
    category: 'Recursion and Backtracking',
    difficulty: 'Medium',
    description: 'Return all unique combinations of candidate values that sum to target. A candidate may be used any number of times; combinations are unordered.',
    constraints: '1 <= len(candidates) <= 30. 2 <= candidates[i] <= 40. Candidates are distinct. 1 <= target <= 40.',
    examples: [
      { input: 'candidates = [2, 3, 6, 7], target = 7', output: '[[2, 2, 3], [7]]' },
      { input: 'candidates = [2, 3, 5], target = 8', output: '[[2, 2, 2, 2], [2, 3, 3], [3, 5]]' },
    ],
    hints: ['Build a partial combination and reduce the remaining target.', 'Pass the current candidate index into recursion so values can repeat without generating reordered duplicates.'],
    starterCode: `def combination_sum(candidates: list[int], target: int) -> list[list[int]]:
    pass
`,
  },
  {
    id: 31,
    slug: 'n-queens',
    title: 'N-Queens',
    category: 'Recursion and Backtracking',
    difficulty: 'Hard',
    description: 'Return the number of distinct ways to place n queens on an n by n chessboard so that no two queens attack each other.',
    constraints: '1 <= n <= 12.',
    examples: [
      { input: 'n = 4', output: '2' },
      { input: 'n = 1', output: '1' },
    ],
    hints: ['Place one queen per row and reject columns already occupied.', 'Track the two diagonal directions as well as columns to prune invalid placements immediately.'],
    starterCode: `def count_n_queens(n: int) -> int:
    pass
`,
  },
  {
    id: 32,
    slug: 'first-repeated-value',
    title: 'First Repeated Value',
    category: 'Hashing',
    difficulty: 'Easy',
    description: 'Scan nums from left to right and return the first value whose second occurrence appears earliest. Return None if every value is unique.',
    constraints: '0 <= len(nums) <= 10^5. -10^9 <= nums[i] <= 10^9.',
    examples: [
      { input: 'nums = [2, 5, 1, 5, 2]', output: '5' },
      { input: 'nums = [1, 2, 3]', output: 'None' },
    ],
    hints: ['Remember values that have already appeared.', 'At each item, check membership before adding it to the seen set.'],
    starterCode: `def first_repeated(nums: list[int]) -> int | None:
    pass
`,
  },
  {
    id: 33,
    slug: 'intersection-of-arrays',
    title: 'Intersection of Two Arrays',
    category: 'Hashing',
    difficulty: 'Easy',
    description: 'Return the distinct values that appear in both arrays. The result may be in any order.',
    constraints: '1 <= len(a), len(b) <= 1000. -1000 <= values <= 1000.',
    examples: [
      { input: 'a = [1, 2, 2, 1], b = [2, 2]', output: '[2]' },
      { input: 'a = [4, 9, 5], b = [9, 4, 9, 8, 4]', output: '[4, 9]' },
    ],
    hints: ['Duplicates do not need to appear more than once in the result.', 'Convert one input to a set and find its intersection with the other input set.'],
    starterCode: `def intersection(a: list[int], b: list[int]) -> list[int]:
    pass
`,
  },
  {
    id: 34,
    slug: 'top-k-frequent-elements',
    title: 'Top K Frequent Elements',
    category: 'Hashing',
    difficulty: 'Medium',
    description: 'Return the k values that occur most often in nums. If frequencies tie, any valid ordering of the tied values is accepted.',
    constraints: '1 <= len(nums) <= 10^5. 1 <= k <= number of distinct values. -10^4 <= nums[i] <= 10^4.',
    examples: [
      { input: 'nums = [1, 1, 1, 2, 2, 3], k = 2', output: '[1, 2]' },
      { input: 'nums = [4, 4, 5], k = 1', output: '[4]' },
    ],
    hints: ['Count each distinct value in a dictionary.', 'Select the k largest frequencies using a heap or frequency buckets.'],
    starterCode: `def top_k_frequent(nums: list[int], k: int) -> list[int]:
    pass
`,
  },
  {
    id: 35,
    slug: 'longest-consecutive-sequence',
    title: 'Longest Consecutive Sequence',
    category: 'Hashing',
    difficulty: 'Hard',
    description: 'Return the length of the longest run of consecutive integer values in nums, regardless of their positions in the array. Target average O(n) time.',
    constraints: '0 <= len(nums) <= 10^5. -10^9 <= nums[i] <= 10^9.',
    examples: [
      { input: 'nums = [100, 4, 200, 1, 3, 2]', output: '4' },
      { input: 'nums = [0, 0, -1]', output: '2' },
    ],
    hints: ['Put values into a set so consecutive membership checks are fast.', 'Only begin counting from a value whose predecessor is absent.'],
    starterCode: `def longest_consecutive(nums: list[int]) -> int:
    pass
`,
  },
  {
    id: 36,
    slug: 'climbing-stairs',
    title: 'Climbing Stairs',
    category: 'Dynamic Programming',
    difficulty: 'Easy',
    description: 'You can climb either one or two steps at a time. Return the number of distinct ways to reach the top of a staircase with n steps.',
    constraints: '1 <= n <= 45.',
    examples: [
      { input: 'n = 2', output: '2' },
      { input: 'n = 5', output: '8' },
    ],
    hints: ['To reach step n, the last move came from step n-1 or n-2.', 'Store only the previous two way counts as you move upward.'],
    starterCode: `def climb_stairs(n: int) -> int:
    pass
`,
  },
  {
    id: 37,
    slug: 'maximum-subarray',
    title: 'Maximum Subarray',
    category: 'Dynamic Programming',
    difficulty: 'Easy',
    description: 'Return the largest sum of any non-empty contiguous subarray.',
    constraints: '1 <= len(nums) <= 10^5. -10^4 <= nums[i] <= 10^4.',
    examples: [
      { input: 'nums = [-2, 1, -3, 4, -1, 2, 1, -5, 4]', output: '6' },
      { input: 'nums = [5, 4, -1, 7, 8]', output: '23' },
    ],
    hints: ['At each value, decide whether to extend the current subarray or start a new one.', 'Track the best subarray sum seen while maintaining the best sum ending at the current position.'],
    starterCode: `def max_subarray(nums: list[int]) -> int:
    pass
`,
  },
  {
    id: 38,
    slug: 'house-robber',
    title: 'House Robber',
    category: 'Dynamic Programming',
    difficulty: 'Medium',
    description: 'Each house contains a non-negative amount of money, but adjacent houses cannot both be robbed. Return the maximum amount that can be collected.',
    constraints: '1 <= len(nums) <= 100. 0 <= nums[i] <= 400.',
    examples: [
      { input: 'nums = [1, 2, 3, 1]', output: '4' },
      { input: 'nums = [2, 7, 9, 3, 1]', output: '12' },
    ],
    hints: ['For each house, either skip it or add its value to the best result two houses earlier.', 'Keep the best totals for the previous one and two positions.'],
    starterCode: `def rob(nums: list[int]) -> int:
    pass
`,
  },
  {
    id: 39,
    slug: 'coin-change',
    title: 'Coin Change',
    category: 'Dynamic Programming',
    difficulty: 'Medium',
    description: 'Given coin denominations and an amount, return the fewest coins needed to make that amount, or -1 if it cannot be made.',
    constraints: '1 <= len(coins) <= 12. 1 <= coins[i] <= 2^31 - 1. 0 <= amount <= 10^4.',
    examples: [
      { input: 'coins = [1, 2, 5], amount = 11', output: '3' },
      { input: 'coins = [2], amount = 3', output: '-1' },
    ],
    hints: ['For each amount, consider using one coin and solving the remaining smaller amount.', 'Build a table from zero upward, taking the minimum reachable count over all denominations.'],
    starterCode: `def coin_change(coins: list[int], amount: int) -> int:
    pass
`,
  },
  {
    id: 40,
    slug: 'edit-distance',
    title: 'Edit Distance',
    category: 'Dynamic Programming',
    difficulty: 'Hard',
    description: 'Return the minimum number of insertions, deletions, and substitutions required to transform word1 into word2.',
    constraints: '0 <= len(word1), len(word2) <= 500. Words contain lowercase English letters.',
    examples: [
      { input: 'word1 = "horse", word2 = "ros"', output: '3' },
      { input: 'word1 = "intention", word2 = "execution"', output: '5' },
    ],
    hints: ['Define a subproblem for transforming prefixes of the two words.', 'If the last characters match, reuse the diagonal result; otherwise take one plus the minimum of insert, delete, and replace.'],
    starterCode: `def edit_distance(word1: str, word2: str) -> int:
    pass
`,
  },
  {
    id: 41,
    slug: 'task-scheduler',
    title: 'Task Scheduler',
    category: 'Queues',
    difficulty: 'Medium',
    description: 'Given a list of CPU tasks and a non-negative cooldown n, return the minimum number of intervals needed to finish all tasks. The same task must be separated by at least n intervals; idle intervals are allowed.',
    constraints: '1 <= len(tasks) <= 10^4. tasks[i] is an uppercase English letter. 0 <= n <= 100.',
    examples: [
      { input: 'tasks = ["A","A","A","B","B","B"], n = 2', output: '8' },
      { input: 'tasks = ["A","A","A","B","B","B"], n = 0', output: '6' },
      { input: 'tasks = ["A","A","A","A","A","A","B","C","D","E","F","G"], n = 2', output: '16' },
    ],
    hints: ['The most frequent task determines the minimum number of cycles.', 'Count how many tasks share the maximum frequency to fill the last cycle.'],
    starterCode: `def least_interval(tasks: list[str], n: int) -> int:
    pass
`,
  },
]
