# Handoff: pymodaq_utils — 2026-12-05 (after /optimize-merge, run 2026-12-05-merge-T-pymodaq_utils-M06-r1)

## Done
- No PR merged this run.
- T-pymodaq_utils-M06: branch agent/pymodaq_utils/refactor/2026-12-04 rebased on dev_agent (head fc102b6fd),
  pr-reviewer verdict **approve** (public_api yes: 3 alias modules now warn on import, as promised in their
  docstrings). PR #34 opened/ready against dev_agent.
  Report: .agents/reports/pymodaq_utils/2026-12-05-pr-review-T-pymodaq_utils-M06-r1.md

## Blocked
- T-pymodaq_utils-M06 / PR #34: merge.py gate = CI red, so the task is now blocked.
  - compile-doc.yml: NEW-FAILURE, exit 100 during "Setup compilation environment". apt got a 404 on
    libegl-mesa0 (stale package index). This is CI infrastructure, not the branch; it still failed on the one
    automatic rerun. Filed as finding `compile-doc.yml|apt-404-stale-index` (repo, kind run).
  - tests-pymodaq.yml pyside6 ubuntu 3.12: segfault, KNOWN-UPSTREAM (also on upstream/dev). Filed as finding
    `tests-pymodaq.yml|tests (ubuntu-latest, pyside6)|crash`.
  - Local checks on fc102b6fd were all green: static, pyqt6 (354/942 passed), pyside6 (354/942 passed).
- PRs #26, #25, #24, #23, #20 still await the human. T-016 blocked.

## Open findings (ranked)
1. compile-doc.yml apt 404: the workflow should run `apt-get update` (or use --fix-missing) before installing.
   This is a repo CI fix, so it needs a task via /optimize-plan or the owner.
2. legacy_to_current.rst was stale (regeneration also added packages.get_entrypoints; kept as script output).
3. task.py backend_checks keeps only the last 400 chars of a crash (finding pyside6-suite-abort-no-dump).

## Next step
Owner: on PR #34, re-run the compile-doc job once apt mirrors recover (or after the workflow fix). If it goes
green, merge #34 by hand, since public_api means it waits for the human anyway. Then mark M06 done through
`plan.py set-status`. The oldest PR waiting for the human is #20.
