# Handoff: pymodaq_utils — 2026-12-05 (after /optimize-run T-pymodaq_utils-019)

## Done
- T-pymodaq_utils-019 (reconcile on load, part 1): branch agent/pymodaq_utils/refactor/2026-12-05-reconcile-on-load
  @6c0972bf0, 281 changed lines, pushed, no PR yet. Opt-in `_reconcile_on_load` (off in BaseConfig/CacheConfig/plugins,
  on in utils/data/gui/pymodaq Config); retyped and list<->scalar keys reset to template, `.bak` last 3, one warning,
  atomic write, reconcile before the user file is read. New tests/config_schema_test.py (11 tests).
- Earlier: T-017 PR #42 merged; T-018 PR #44 merged; T-021 PR #45 open, awaiting the human.

## Open findings (ranked)
1. `config.py` get_set_path: mkdir() without parents=True, missing PYMODAQ_CONFIG_DIR -> import FileNotFoundError (filed). [risk: low]
2. `config.py` _reconcile_on_load inherited by external plugins subclassing utils Config (filed, unverified). [risk: medium]
3. `config.py:114-121` get_set_path PermissionError fallback untested (filed). [risk: low]
4. pymodaq_data/gui/pymodaq test suites still use real ~/.pymodaq (filed). [risk: medium]
5. `--cov=pymodaq_utils.config` fails at collection; use `--cov=pymodaq_utils`. [risk: low]
6. extension_loading_test test_load[Sequencer] flaky under pyside6 (filed). [risk: low]

## Blocked
- T-016 blocked. T-020 waits for T-019's PR merged, fresh branch off dev_agent (arbiter, binding).

## Next step
`/optimize-merge T-pymodaq_utils-019` (pr-reviewer should check the specialist's choices: scalar->list also reset,
int/float same type, missing keys alone added without backup/warning, unwritable file -> warning not raise).

## Evidence
- tests: task.py checks pyqt6/pyside6: utils 365 passed; data 703 passed; gui 1 failed + 2 errors pre-existing
  (editor_cache_test, editor_test, action_manager_test::test_icon_qt); pymodaq green (pyside6: Sequencer flaky).
- lint/layering: flake8 blocking set 0, layering 3 passed, merge_gate lint OK.
- coverage diff config.py: 81% (337 st, 63 miss) -> 85% (402 st, 60 miss).
- specialist report: .agents/reports/pymodaq_utils/2026-12-05-T-pymodaq_utils-019-spec-refactor.md
