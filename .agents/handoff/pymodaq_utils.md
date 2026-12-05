# Handoff: pymodaq_utils — 2026-12-05 (after /optimize-run T-pymodaq_utils-019, not started)

## Done
- T-pymodaq_utils-017: PR #42 merged (docstring only).
- T-pymodaq_utils-018: pr-reviewer approve (r1), PR #44 ready, CI green (tests-utils, typing, compile-doc).
  Not auto-merged: medium risk, touches tests (conftest.py, config_test.py). Awaiting the human.
- T-pymodaq_utils-019: run 2026-12-05 17:33Z did NOT start it: its `depends on` (T-018 merged, arbiter
  ruling, binding) is unmet, PR #44 still OPEN. No branch, no specialist, plan status unchanged (approved).

## Open findings (ranked)
1. `config.py:114-121` get_set_path PermissionError fallback untested (filed by merge.py decide). [risk: low]
2. pymodaq_data/gui/pymodaq test suites still use real ~/.pymodaq (filed). [risk: medium]
3. `--cov=pymodaq_utils.config` fails at collection (numpy reload), base too; use `--cov=pymodaq_utils`. [risk: low]
4. task.py backend_checks keeps only the last 400 chars of a crash (pyside6-suite-abort-no-dump). [risk: low]
5. task.py start does not check a plan's `depends on` (filed, scope agents). [risk: low]
6. Reviewer note (untested): on Windows the session temp dir cleanup may leave the folder if a log file is open.

## Blocked
- T-016 blocked.
- T-019 waits for PR #44 merged; T-020 waits for T-019's PR merged (arbiter, binding).

## Next step
- Human: review and merge PR #44 (https://github.com/Ashwolaa/PyMoDAQ/pull/44) into dev_agent.
  Then `/optimize-run T-pymodaq_utils-019` (refactor, high risk) on a fresh branch.
  T-021 is independent and can run any time: `/optimize-run T-pymodaq_utils-021`.

## Evidence
- review: .agents/reports/pymodaq_utils/2026-12-05-pr-review-T-pymodaq_utils-018-r1.md
- specialist report: .agents/reports/pymodaq_utils/2026-12-05-T-pymodaq_utils-018-test-agent.md
- dependency: .agents/plans/2026-12-05-pymodaq_utils.md (header "Order", T-019 `depends on`)
