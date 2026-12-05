# Handoff: pymodaq_scripting — 2026-12-05 /optimize-merge (max 40 lines, overwrite each run)

## Done
- No PR merged this run. Earlier: T-001 PR #27, T-002 PR #28 merged.
- Side note: PR #44 (pymodaq_utils test-quality) was merged by the human during this run; registry synced.

## Blocked
- T-pymodaq_scripting-003 (docs), PR #49 (open, ready, https://github.com/Ashwolaa/PyMoDAQ/pull/49):
  pr-reviewer APPROVED (report .agents/reports/pymodaq_scripting/2026-12-05-pr-review-T-pymodaq_scripting-003-r1.md).
  The PR CI failed on infrastructure, not code: tests-scripting.yml step "Install the libraries Qt needs" got
  apt 404 on libegl-mesa0 (stale index) in all 4 Python jobs, also after the gate's one rerun (run 47555277263).
  compile-doc.yml and typing.yml passed. Filed as finding ci-apt-mesa-404-qt-libs.
  Plan status became "blocked — PR CI red" through merge.py.

## Open findings (ranked)
1. ci-apt-mesa-404-qt-libs: the workflow's apt install needs `apt-get update` (or --fix-missing) first [risk: low, blocks all scripting PRs]
2. scripting-dataactuator-decode-without-pymodaq: without pymodaq a DataActuator position fails to decode
   (ValueError); move future may never complete [risk: medium]
3. scripting-examples-connect-on-import (examples/*.py connect to LECO at import) [risk: low]
4. docs-automodule-not-idempotent (automodule.py:25-26 duplicates :exclude-members: on a second run) [risk: low]
5. docs/src/user_folder/scripting.rst "A Complete Scan Script": never imports pymodaq, may hang (pr-reviewer, unverified)

## Next step
- Human: PR #49 is approved and waiting. Either rerun its CI once the Ubuntu mirror recovers and merge, or fix the
  workflow first (finding 1, via /optimize-plan) and run `/optimize-merge T-pymodaq_scripting-003` again.
- Then `/optimize-run T-pymodaq_scripting-004` (approved); T-005 proposed (needs the human).

## Notes
- merge.py close committed its ledger line but its push was rejected (remote moved by the PR #44 merge); the state
  commit was rebased and pushed by hand, close was not rerun (that would duplicate the ledger line), so the run
  record has no "closed" stamp.
