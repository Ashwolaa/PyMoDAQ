# Handoff: pymodaq_utils — 2026-12-05 (/optimize-run T-020, run 2026-12-05-run-T-pymodaq_utils-020)

## Done
- T-020 (part 1 of 3) on `agent/pymodaq_utils/refactor/2026-12-05-reconcile-on-load-2` @ a8109f9fe, pushed, no PR yet.
  - Correction note: under pytest `_reconcile_files` **skips** (no backup, no rewrite, no snapshot, one warning)
    unless both files are inside PYMODAQ_CONFIG_DIR; shared check `_write_refused_under_pytest` with save()
    (save() unchanged in behaviour). Test covers the var pointing elsewhere and unset.
  - Template snapshot `config/.template_snapshots/<name>.toml`; rewritten only when the template changed; no
    snapshot -> only written; untouched system value (== old snapshot) takes the new default, backup + one warning.
    User file never counts as untouched (specialist's choice: explicit overrides). Plugin-style subclass byte-identical.
  - 190 changed lines (config.py +63/-30, config_schema_test.py +97).
- Local checks: flake8 0, layering 3 passed, merge_gate lint OK; pymodaq_utils 378 passed / 1 skipped on pyqt6 and pyside6.
- The branch-name collision is gone (task.py now suffixes `-2`).
- Earlier: T-017 PR #42, T-018 PR #44, T-019 PR #50 merged; T-021 PR #45 open, awaiting the human.

## Open findings (ranked)
1. T-020 remainder: `config_schema_version` + migrations + plugin opt-in (~120 lines, new public API), and the docs
   page on versioning a plugin template, need follow-up tasks via /optimize-plan (filed). [risk: high]
2. load() still writes outside PYMODAQ_CONFIG_DIR under pytest (check_config, file creation); predates T-020 (filed). [risk: medium]
3. pymodaq/gui/data conftests may not set PYMODAQ_CONFIG_DIR (unverified) -> "Not reconciling" warning per load (filed). [risk: low]
4. Reviewer should check: "user file never untouched" choice against grill config-reconcile Direction. [risk: medium]
5. `config.py` get_set_path mkdir without parents=True; Config subclass inherits `_reconcile_on_load` (filed earlier).
6. Specialist prompt asks merge_gate lint before commit; lint checks committed changes only (filed). [risk: low]

## Blocked
- none

## Next step
`/optimize-merge T-pymodaq_utils-020` (pr-reviewer; high risk -> PR waits for the human).
Then `/optimize-plan pymodaq_utils` to turn finding 1 into the migrations task and a docs task.

## Evidence
- task.py checks 2026-12-05-run-T-pymodaq_utils-020 (static, pyqt6, pyside6): all exit 0.
- Worker logs: PyMoDAQ/.git/agent-runs/2026-12-05-run-T-pymodaq_utils-020.checks-{pyqt6,pyside6}.log
