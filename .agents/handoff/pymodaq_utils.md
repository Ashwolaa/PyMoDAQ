# Handoff: pymodaq_utils — 2026-12-05 (after /optimize-merge)

## Done
- T-pymodaq_utils-019 (reconcile on load, part 1): pr-reviewer approved (r1), PR #50 ready, CI green (all 6
  workflows). Not auto-merged: high risk, touches tests, touches UI scopes. Awaiting the human.
- Earlier: T-017 PR #42 merged; T-018 PR #44 merged; T-021 PR #45 open, awaiting the human.

## Open findings (ranked)
1. `config.py` get_set_path: mkdir() without parents=True, missing PYMODAQ_CONFIG_DIR -> import FileNotFoundError (filed). [risk: low]
2. `config.py` Config subclass inherits `_reconcile_on_load` = on: external plugins subclassing core Config would
   reconcile too (filed twice: run + review; unverified whether any plugin does). [risk: medium]
3. `config.py:114-121` get_set_path PermissionError fallback untested (filed). [risk: low]
4. pymodaq_data/gui/pymodaq test suites still use real ~/.pymodaq (filed). [risk: medium]
5. `--cov=pymodaq_utils.config` fails at collection; use `--cov=pymodaq_utils`. [risk: low]
6. extension_loading_test test_load[Sequencer] flaky under pyside6 (filed). [risk: low]

## Blocked
- T-016 blocked. T-020 waits for PR #50 merged, then a fresh branch off dev_agent (arbiter, binding).

## Next step
Human: review/merge PR #50 (https://github.com/Ashwolaa/PyMoDAQ/pull/50); reviewer notes: int<->float not a type
change (documented), Config-subclass inheritance (finding 2). Also PR #45 (T-021) still waiting.
After #50 merges: `/optimize-run T-pymodaq_utils-020`.

## Evidence
- review: .agents/reports/pymodaq_utils/2026-12-05-pr-review-T-pymodaq_utils-019-r1.md (approve; utils 363 passed
  3 skipped; new tests 7 fail on dev_agent code; config.py coverage 81% -> 85%).
- merge checks after rebase: static only (flake8 blocking 0, layering 3 passed, merge_gate lint OK, 281 lines).
- PR CI: compile-doc, tests-data/gui/pymodaq/utils, typing all ok.
- Side effect noted by pr-reviewer: one import without PYMODAQ_CONFIG_DIR rewrote ~/.pymodaq/config/utils.toml via
  atexit save (no .bak, contents not compared).
