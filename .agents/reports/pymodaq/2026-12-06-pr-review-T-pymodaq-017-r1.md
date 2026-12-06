verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq-017 r1 (merge run 2026-12-06-merge-T-pymodaq-017-r1)

Branch agent-tool/T-pymodaq-017, diff 2 files, +32/-1 (task.py, test_scripts.py). Tool code only.

## Checks
1. Task match / drift: the diff swaps `(stdout+stderr).strip()[-400:]` for `crash_of(...)` in the
   "pytest failed without a failing test id" branch of backend_checks (.agents/scripts/task.py:285-286) and adds
   `crash_of` (task.py:257-261) next to `dump_of`. Nothing else changed; no reformatting.
   `merge_gate.py lint --branch agent-tool/T-pymodaq-017 --task-id T-pymodaq-017`: LINT OK (33 changed lines,
   tool code only, trailers present).
2. Correctness: `crash_of` returns the text from the first "Fatal Python error" up to 1500 characters, otherwise the
   same last 400 characters as before, so output with no fatal block is unchanged. The only other reader of
   `entry["error"]` is task.py:503 (`e.get("new") or e.get("error")`), which only tests whether it is set: a longer
   string changes nothing there. Same pattern as `dump_of`. No new exception path (str.find/slicing only).
3. Behaviour/API: internal script, no public PyMoDAQ name touched. Behaviour change (intended): the recorded error
   text of a crashed check now carries the faulthandler block (at most ~1570 chars instead of ~470).
4. Tests: copied the branch's test_scripts.py next to the original as `test_scripts_review_tmp_test.py` and ran it against dev_agent code
   (-k backend_checks): test_backend_checks_keeps_the_fatal_python_error_block_of_a_crash FAILS (the old code
   keeps only the "xxx...footer" tail); test_backend_checks_falls_back_to_the_tail_without_a_fatal_block passes
   (expected: fallback behaviour unchanged). Temp file deleted, git status clean. Assertions check content
   ("Fatal Python error: Segmentation fault", "in teardown", exact tail end, "start" dropped), not just "no exception".
5. Docstring: the `crash_of` docstring matches the code (n=1500 cap, tail=400 fallback).

## Findings
none blocking.

outside: .agents/scripts/task.py:backend_checks|xdist-crash-path | with test_crash_isolation (-p xdist -n 1, max-worker-restart) a worker crash is usually reported as a FAILED test id, so this branch may rarely fire and the worker's faulthandler output may not reach the controller's stdout/stderr (unverified)

summary: backend_checks now records the 'Fatal Python error' faulthandler block of a crashed check (capped at 1500 chars) instead of only the last 400 characters, with a test that fails without the fix.
