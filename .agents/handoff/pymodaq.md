# Handoff: pymodaq — 2026-12-05 /optimize-merge (max 40 lines, overwrite each run)

## Done
- None merged this run.
- T-pymodaq-005: rebased onto dev_agent (head e27893b1d), local checks green: flake8 0, layering 3 passed, lint OK,
  pyqt6 942 passed / 16 skipped, pyside6 942 passed / 16 skipped. pr-reviewer approved it, with no public API or
  behaviour change. PR #38 was opened and marked ready.

## Blocked
- T-pymodaq-005 / PR #38: CI is red only on compile-doc (exit 100). The setup step's apt install hits a 404 on
  libegl-mesa0, so the branch did not cause it. tests-pymodaq and typing are green, and the human can merge it.
- T-pymodaq-004 / PR #37: the same compile-doc block. pr-reviewer approved it, and the human can merge it.
- T-pymodaq-003 / PR #36: legacy_to_current_test failed (pyside6), so it waits for the human.
- T-pymodaq-001 / PR #35: waiting for the human. The plan line still says "awaiting review", which is stale.
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine). The owner has to decide on a hard-rule-6 exception.

## Open findings (ranked)
1. compile-doc.yml|apt-404-stale-index (seen 3x, plus duplicate keys compile-doc-apt-404 and
   compile-doc.yml|apt-get 404|exit 100): compile-doc.yml needs `apt-get update` before it installs anything. It
   blocks every agent PR's merge gate, so it should become a task through /optimize-plan. [risk: low]
2. The pyside6 segfault on CI is KNOWN-UPSTREAM.
3. The local pyside6 suite takes 12.8 min, against 4.9 min for pyqt6 with the same 942 tests (not investigated).

## Next step
The human reviews and merges PR #38 and PR #37 (CI red only because of finding 1). PR #35 and PR #36 are also waiting.
After that: /optimize-run T-pymodaq-007 (approved). T-010 waits until PR #35 is merged.

## Evidence
- review: .agents/reports/pymodaq/2026-12-05-pr-review-T-pymodaq-005-r1.md
- CI: https://github.com/Ashwolaa/PyMoDAQ/actions/runs/47512669795 (compile-doc, apt 404, 2 attempts)
