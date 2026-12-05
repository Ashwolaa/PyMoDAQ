# Handoff: pymodaq_utils — 2026-12-05 (/optimize-merge, run 2026-12-05-merge-T-pymodaq_utils-020-r1)

## Done
- T-020 (part 1 of 3: template snapshot + untouched defaults + pytest guard) reviewed by pr-reviewer: approve.
  PR #52 ready, CI green (compile-doc, tests-utils, typing). Not auto-merged: high risk + touches tests.
  Review: .agents/reports/pymodaq_utils/2026-12-05-pr-review-T-pymodaq_utils-020-r1.md
- Earlier merged: T-017 PR #42, T-018 PR #44, T-019 PR #50.

## Awaiting the human
- PR #52 (T-020 part 1): registry risk high; plan risk high; touches tests (config_schema_test.py).
- PR #45 (T-021): touches tests (plugin_scaffold_test.py).

## Open findings (ranked)
1. T-020 remainder: `config_schema_version` + migrations + plugin opt-in (new public API) and the docs page on
   versioning a plugin template need follow-up tasks via /optimize-plan (filed). Plan status for T-020 says
   "PR #52 open"; reviewer notes it is only part 1 of 3. [risk: high]
2. load() still writes outside PYMODAQ_CONFIG_DIR under pytest (check_config, file creation); predates T-020 (filed). [risk: medium]
3. pymodaq/gui/data conftests may not set PYMODAQ_CONFIG_DIR (unverified) -> "Not reconciling" warning per load (filed). [risk: low]
4. Reviewer minor notes (no change needed): test at config_schema_test.py:235 does not assert exactly one warning;
   `_write_toml_atomically` docstring "(same permissions)" only true when target exists.
5. `config.py` get_set_path mkdir without parents=True; Config subclass inherits `_reconcile_on_load` (filed earlier).

## Blocked
- none

## Next step
Human: review/merge PR #52 (then PR #45). After that, `/optimize-plan pymodaq_utils` to turn finding 1 into the
migrations task and the docs task.
