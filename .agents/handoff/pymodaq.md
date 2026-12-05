# Handoff: pymodaq — 2026-12-05 (max 40 lines, overwrite each run)

## Done
- No PR merged this run.
- T-pymodaq-003 (run 2026-12-05-merge-T-pymodaq-003-r1): pr-reviewer approved (no public API change; return
  values unchanged; errors still swallowed and now logged). PR #36 opened and marked ready. Report:
  .agents/reports/pymodaq/2026-12-05-pr-review-T-pymodaq-003-r1.md

## Blocked
- T-pymodaq-003 / PR #36: blocked because PR CI is red. The diff did not cause it:
  - All 4 red test jobs (ubuntu 3.11/3.14 pyqt6, ubuntu 3.12 pyside6, windows 3.12 pyqt6) fail on the same
    single test: `legacy_to_current_test::test_page_is_up_to_date`. That test also fails on the dev_agent base
    in local checks, but ci.py reports it as NEW because it compares with upstream/dev.
  - coverage-update fails as a consequence of those jobs.
  - compile-doc fails in setup: apt 404 on libegl-mesa0.
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine). The owner decides on a hard-rule-6 exception.
- T-pymodaq_utils-M12: still blocked with CI red.

## Open findings (ranked)
1. dev-agent-legacy-to-current-stale (same issue as legacy-to-current-stale): this one failing test turns every
   pymodaq PR red. Fix: regenerate docs/legacy_to_current.py output on dev_agent, or make ci.py treat failures
   already present on the dev_agent base as pre-existing.
2. compile-doc-apt-404: the workflow needs `apt-get update` before it installs packages.
3. pyside6-suite-abort-gc: the first local pyside6 run aborted after about 70 tests and dumped core. The rerun
   was green. This is the known random PySide6 abort during garbage collection.

## Next step
Owner: fix finding 1, then rerun the PR #36 checks and `/optimize-merge T-pymodaq-003`. Merging #36 by hand is an
alternative: its only test failure is the pre-existing one.
Other open PRs on dev_agent: #35 (T-001) and #34 (T-pymodaq_utils-M06), both waiting for the gate or the human.
T-004, T-005 and T-007 are approved and can go to /optimize-run. T-010 waits until T-001 merges.

## Evidence
- local (head fb89e139a): flake8 0, layering 3 passed, merge_gate lint OK (22 lines)
- pyqt6 and pyside6 (rerun): each 941 passed, 16 skipped, 1 failed (pre-existing)
- PR CI: runs 47501507033 (tests) and 47501507080 (docs). typing passed.
