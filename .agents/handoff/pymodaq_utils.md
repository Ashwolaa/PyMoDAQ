# Handoff pymodaq_utils (2026-12-07, /optimize-merge)

## Done
- Synced: #59, #60, #61, #62 merged by the human/gate earlier (registry updated).

## Open
- T-pymodaq_utils-022 (agent/pymodaq_utils/refactor/2026-12-07): pr-reviewer approved
  (get_set_path mkdir(parents=True); 4 new tests, 3 fail without the fix). PR #63, CI green.
  Awaiting the human: the PR touches tests (config_test.py, new tests only, none weakened).

## Blocked
- none

## Next step
- Human: review and merge PR #63 (https://github.com/Ashwolaa/PyMoDAQ/pull/63).

## Findings filed
- config.py get_set_path: is_dir() then mkdir() without exist_ok (pre-existing, unverified at runtime).

Report: .agents/reports/pymodaq_utils/2026-12-07-pr-review-T-pymodaq_utils-022-r1.md
