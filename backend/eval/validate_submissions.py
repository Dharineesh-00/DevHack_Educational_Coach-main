"""
Check that every labelled submission in ``eval/submissions.json`` behaves as
its label says, without calling any LLM.

* complexity_analysis_error -> must pass every deterministic test
  (the flaw is cost, not output)
* every other label          -> must fail at least one test

Run from backend/:  python eval/validate_submissions.py
Exit code 1 if any submission contradicts its label.
"""

from __future__ import annotations

import asyncio
import collections
import json
import logging
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from problems.definitions import get_problem  # noqa: E402
from services.piston_runner import PistonClient  # noqa: E402
from services.test_runner import run_deterministic_tests  # noqa: E402


async def main() -> int:
    logging.disable(logging.WARNING)
    subs = json.loads((HERE / "submissions.json").read_text())
    piston = PistonClient()
    bad = 0
    reasons = collections.Counter()
    for s in subs:
        r = await run_deterministic_tests(piston_client=piston, problem=get_problem(s["problem_id"]), code=s["code"])
        should_pass = s["label"] == "complexity_analysis_error"
        ok = (r.status == "passed") if should_pass else (r.status != "passed")
        bad += not ok
        reasons[r.reason] += 1
        print(f"{'OK ' if ok else 'BAD'} {s['id']} {s['problem_id']:<19} {s['label']:<26} "
              f"{r.summary.passed}/{r.summary.total} {r.reason}")
    print(f"\n{len(subs)} submissions, {bad} contradict their label. Outcomes: {dict(reasons)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
