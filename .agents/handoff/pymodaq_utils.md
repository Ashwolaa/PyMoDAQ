# Handoff: pymodaq_utils — 2026-12-07 (/optimize-run T-pymodaq_utils-025 r1)

## Done
- T-pymodaq_utils-025 reworked (review r1, two wording fixes, spec-docs): branch agent/pymodaq_utils/docs/2026-12-07,
  commit fd01b2501, pushed (force-with-lease after rebase). No PR yet.
  1. removed the leftover "(unverified: ...)" note in config_versioning.rst
  2. "left untouched" reworded: the system file is not rewritten by the reconcile, but load() still runs check_config
     and can add missing template keys (config.py:661-663).

## Open findings (ranked)
1. BaseConfig docstring says migrations run "after a backup", but `_migrate` runs before the backup [risk: low]

## Blocked
- T-pymodaq_utils-026 vetoed as scoped (needs re-scope by the human).

## Next step
/optimize-merge T-pymodaq_utils-025 (pr-reviewer re-check, then PR). Sphinx not built locally: CI compile-doc checks.

## Evidence
- checks: layering 3 passed; merge_gate lint OK (112 changed lines); pyqt6/pyside6: no package touched, no scope tests.
