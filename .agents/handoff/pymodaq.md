# Handoff: pymodaq — 2026-12-05 (max 40 lines, overwrite each run)

## Done
- Nothing merged this run.
- T-pymodaq-001 (merge run 2026-12-05-merge-T-pymodaq-001-r1): rebased on dev_agent (head b59c84998), pr-reviewer
  approved (report .agents/reports/pymodaq/2026-12-05-pr-review-T-pymodaq-001-r1.md), PR #35 opened and ready.

## Blocked
- T-pymodaq-001 / PR #35: `merge.py gate` cannot finish. ci.py verdict() reruns failed jobs on every call
  (no run_attempt check). One CI attempt takes ~12 min (pyside6 job), more than a 540 s call, so each call
  starts a new attempt: runs 47493505076 / 47493505135 reached attempt 4. Gate was stopped there; the run
  is not closed (`merge.py close` needs a gate outcome). Finding: ci.py:verdict|rerun-not-resumable.
  PR #35 CI failures, identical in attempts 1-3, all pre-existing:
  `legacy_to_current_test::test_page_is_up_to_date` in all 4 test jobs (finding legacy-to-current-stale),
  compile-doc setup exit 100 (finding compile-doc.yml|apt-404-stale-index).
- T-pymodaq-002 was vetoed: qtpy has no PyQt6 QtStateMachine. The owner must decide whether states.py is an
  exception to hard rule 6.
- T-pymodaq_utils-M12 (agent/pymodaq/test-quality/2026-11-22) is still blocked with CI red.

## Open findings (ranked)
1. ci.py:verdict|rerun-not-resumable (agents): gate livelock, blocks every PR whose CI takes > 540 s. Needs a
   spec-tool fix (skip the rerun when run_attempt > 1, or persist the rerun per run id).
2. legacy-to-current-stale: regenerate docs/legacy_to_current.py output; it reds every pymodaq PR.
3. pyside6-suite-abort-no-dump: the local pyside6 check aborted again (rc 134, ~6 tests in); on CI the same head
   ran the full pyside6 suite (919 passed), so the diff is not the cause.

## Next step
PR #35 waits for the human: either merge it by hand (only pre-existing failures), or fix the ci.py rerun bug
(agent-tool branch) and re-run `/optimize-merge T-pymodaq-001`, which resumes the open run. T-pymodaq-010 starts
only after T-001 merges (arbiter ruling); T-003/004/005 can run first.

## Evidence
- local: flake8 0, layering 3 passed, merge_gate lint OK (41 lines); pyqt6 1 failed (pre-existing) / 941 passed;
  pyside6 aborted (known crash)
- PR CI (attempts 1-3): every test job 1 failed (pre-existing) / 919 passed; compile-doc exit 100
