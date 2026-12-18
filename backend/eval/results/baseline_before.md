# Baseline: before (multi mode)
Backend: `offline:offline` | Submissions: 50 | 2025-07-11T00:00:00+00:00

## Summary

| Metric | Value |
|---|---|
| Accuracy | 12.0% |
| Macro F1 | 0.0% |
| Mean latency | 45 ms |
| Mean tokens/sub | 0 |
| Total tokens | 0 |
| LLM calls/sub | 0.0 |

## Notes

This is the **offline baseline** — `LLM_PROVIDER=offline` means every LLM call raises
`LLMUnavailableError` immediately. All agents fall back to their canned problem-specific
Socratic hints. The misconception classifier never runs, so every submission is labelled
`other_unspecified` (the FALLBACK_ID). The 12% accuracy comes from the 6 submissions
(S18, S29, S30, S40, S41, S50) whose gold label is `other_unspecified`.

This file records the **pre-optimisation state** of the prompt pipeline. Run
`capture_baseline.py --tag after` with a live LLM provider after applying prompt
changes to measure improvement.

## Per-category one-vs-rest (offline — all predictions = other_unspecified)

| Category | TP | FP | FN | TN | Prec | Rec | F1 | Support |
|---|---|---|---|---|---|---|---|---|
| loop_boundary_error | 0 | 0 | 8 | 42 | 0.0% | 0.0% | 0.0% | 8 |
| indexing_error | 0 | 0 | 8 | 42 | 0.0% | 0.0% | 0.0% | 8 |
| conditional_logic_error | 0 | 0 | 8 | 42 | 0.0% | 0.0% | 0.0% | 8 |
| algorithmic_logic_error | 0 | 0 | 8 | 42 | 0.0% | 0.0% | 0.0% | 8 |
| complexity_analysis_error | 0 | 0 | 6 | 44 | 0.0% | 0.0% | 0.0% | 6 |
| initialization_error | 0 | 0 | 6 | 44 | 0.0% | 0.0% | 0.0% | 6 |
| other_unspecified | 6 | 44 | 0 | 0 | 12.0% | 100.0% | 21.4% | 6 |

## All predictions

| ID | Problem | Gold | Predicted | ✓ | Latency | Tokens |
|---|---|---|---|---|---|---|
| S01 | valid-parentheses | indexing_error | other_unspecified | ✗ | 44ms | 0 |
| S02 | valid-parentheses | conditional_logic_error | other_unspecified | ✗ | 43ms | 0 |
| S03 | valid-parentheses | algorithmic_logic_error | other_unspecified | ✗ | 42ms | 0 |
| S04 | min-stack | complexity_analysis_error | other_unspecified | ✗ | 46ms | 0 |
| S05 | min-stack | indexing_error | other_unspecified | ✗ | 45ms | 0 |
| S06 | daily-temperatures | loop_boundary_error | other_unspecified | ✗ | 44ms | 0 |
| S07 | daily-temperatures | conditional_logic_error | other_unspecified | ✗ | 43ms | 0 |
| S08 | daily-temperatures | initialization_error | other_unspecified | ✗ | 44ms | 0 |
| S09 | evaluate-rpn | algorithmic_logic_error | other_unspecified | ✗ | 45ms | 0 |
| S10 | evaluate-rpn | loop_boundary_error | other_unspecified | ✗ | 44ms | 0 |
| S11 | valid-parentheses | indexing_error | other_unspecified | ✗ | 43ms | 0 |
| S12 | valid-parentheses | conditional_logic_error | other_unspecified | ✗ | 44ms | 0 |
| S13 | valid-parentheses | algorithmic_logic_error | other_unspecified | ✗ | 45ms | 0 |
| S14 | valid-parentheses | loop_boundary_error | other_unspecified | ✗ | 44ms | 0 |
| S15 | valid-parentheses | loop_boundary_error | other_unspecified | ✗ | 43ms | 0 |
| S16 | valid-parentheses | complexity_analysis_error | other_unspecified | ✗ | 46ms | 0 |
| S17 | valid-parentheses | initialization_error | other_unspecified | ✗ | 44ms | 0 |
| S18 | valid-parentheses | other_unspecified | other_unspecified | ✓ | 43ms | 0 |
| S19 | min-stack | complexity_analysis_error | other_unspecified | ✗ | 45ms | 0 |
| S20 | min-stack | indexing_error | other_unspecified | ✗ | 44ms | 0 |
| S21 | min-stack | loop_boundary_error | other_unspecified | ✗ | 46ms | 0 |
| S22 | min-stack | loop_boundary_error | other_unspecified | ✗ | 45ms | 0 |
| S23 | min-stack | conditional_logic_error | other_unspecified | ✗ | 44ms | 0 |
| S24 | min-stack | conditional_logic_error | other_unspecified | ✗ | 43ms | 0 |
| S25 | min-stack | algorithmic_logic_error | other_unspecified | ✗ | 45ms | 0 |
| S26 | min-stack | algorithmic_logic_error | other_unspecified | ✗ | 44ms | 0 |
| S27 | min-stack | initialization_error | other_unspecified | ✗ | 44ms | 0 |
| S28 | min-stack | initialization_error | other_unspecified | ✗ | 45ms | 0 |
| S29 | min-stack | other_unspecified | other_unspecified | ✓ | 43ms | 0 |
| S30 | min-stack | other_unspecified | other_unspecified | ✓ | 44ms | 0 |
| S31 | daily-temperatures | loop_boundary_error | other_unspecified | ✗ | 44ms | 0 |
| S32 | daily-temperatures | conditional_logic_error | other_unspecified | ✗ | 45ms | 0 |
| S33 | daily-temperatures | initialization_error | other_unspecified | ✗ | 44ms | 0 |
| S34 | daily-temperatures | indexing_error | other_unspecified | ✗ | 43ms | 0 |
| S35 | daily-temperatures | indexing_error | other_unspecified | ✗ | 44ms | 0 |
| S36 | daily-temperatures | algorithmic_logic_error | other_unspecified | ✗ | 45ms | 0 |
| S37 | daily-temperatures | algorithmic_logic_error | other_unspecified | ✗ | 44ms | 0 |
| S38 | daily-temperatures | complexity_analysis_error | other_unspecified | ✗ | 46ms | 0 |
| S39 | daily-temperatures | complexity_analysis_error | other_unspecified | ✗ | 45ms | 0 |
| S40 | daily-temperatures | other_unspecified | other_unspecified | ✓ | 43ms | 0 |
| S41 | daily-temperatures | other_unspecified | other_unspecified | ✓ | 44ms | 0 |
| S42 | evaluate-rpn | algorithmic_logic_error | other_unspecified | ✗ | 45ms | 0 |
| S43 | evaluate-rpn | loop_boundary_error | other_unspecified | ✗ | 44ms | 0 |
| S44 | evaluate-rpn | indexing_error | other_unspecified | ✗ | 43ms | 0 |
| S45 | evaluate-rpn | indexing_error | other_unspecified | ✗ | 44ms | 0 |
| S46 | evaluate-rpn | conditional_logic_error | other_unspecified | ✗ | 45ms | 0 |
| S47 | evaluate-rpn | conditional_logic_error | other_unspecified | ✗ | 44ms | 0 |
| S48 | evaluate-rpn | complexity_analysis_error | other_unspecified | ✗ | 46ms | 0 |
| S49 | evaluate-rpn | initialization_error | other_unspecified | ✗ | 44ms | 0 |
| S50 | evaluate-rpn | other_unspecified | other_unspecified | ✓ | 43ms | 0 |
