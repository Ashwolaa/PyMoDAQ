# Handoff: pymodaq_scripting — 2026-12-05 /optimize-merge (max 40 lines, overwrite each run)

## Done
- Nothing merged this run. Earlier: T-001 PR #27, T-002 PR #28 merged.

## Blocked
- T-pymodaq_scripting-004, PR #51 (run 2026-12-05-merge-T-pymodaq_scripting-004-r1): pr-reviewer approved
  (no API/behaviour change; report .agents/reports/pymodaq_scripting/2026-12-05-pr-review-T-pymodaq_scripting-004-r1.md).
  Rebase touched none of its files; static checks green. PR CI red on infrastructure only: run 47560776742,
  4/4 jobs exit 100 at "Install the libraries Qt needs" (apt 404 libegl-mesa0), also after the rerun; no test ran.
- T-pymodaq_scripting-003, PR #49: pr-reviewer approved; same apt 404 (run 47555277263).
- T-005 (lost-update race on futures) is `proposed`: needs the human; must start from dev_agent after T-004 merged
  (arbiter ruling: both edit utils.py) and re-read line numbers.

## Open findings (ranked)
1. ci-apt-mesa-404-qt-libs (seen 2x): tests-scripting.yml:78 runs `apt-get install` without `apt-get update`;
   compile-doc.yml:30 already has the fix. Blocks every scripting PR's CI [risk: low]
2. scripting-dataactuator-decode-without-pymodaq: without pymodaq a DataActuator position fails to decode;
   move future may never complete [risk: medium]
3. scripting-examples-connect-on-import (examples/*.py connect to LECO at import) [risk: low]
4. docs-automodule-not-idempotent (automodule.py:25-26) [risk: low]
5. scripting.rst "A Complete Scan Script": never imports pymodaq, may hang (unverified) [risk: low]

## Next step
Human: fix finding 1 (add `sudo apt-get update` before the install in tests-scripting.yml, as in compile-doc.yml)
or rerun CI once the Ubuntu mirror recovers; then `/optimize-merge T-pymodaq_scripting-003` and
`/optimize-merge T-pymodaq_scripting-004` (PRs #49 and #51 are open and ready).
