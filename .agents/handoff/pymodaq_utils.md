# Handoff: pymodaq_utils — 2026-12-07 (/optimize-run T-pymodaq_utils-024)

## Done
- T-pymodaq_utils-024: BaseConfig.config_schema_version (None = off) and config_migrations {v: fn}; commit 0d8d0f1ec, 117 changed lines.
  Branch agent/pymodaq_utils/refactor/2026-12-07-config-schema-version, pushed, no PR yet.
- Gate is `_reconcile_on_load or config_schema_version is not None`; order backup -> migrations -> one warning -> atomic write.
- Version lives only in config/.template_snapshots/<name>.toml (schema_version), never in the user's toml.

## Open findings (ranked)
1. Opted-in plugin gets full reconcile (retype reset, missing keys), not only migrations [risk: low]
2. Failed-migration warning reuses the "values reset to template default" opening wording [risk: low]
3. Versioned snapshot is written only if every existing file reconciled cleanly; stricter than unversioned [risk: low]

## Blocked
- T-pymodaq_utils-025 (docs) waits for 024 to merge; T-026 vetoed as scoped.

## Next step
Human: /optimize-merge T-pymodaq_utils-024 (risk high: pr-reviewer, then the human merges). Then re-propose T-025.

## Evidence
- tests: pymodaq_utils pyqt6 387 passed 1 skipped; pyside6 387 passed 1 skipped
- flake8 blocking 0, layering 3 passed, merge_gate lint OK
- coverage diff: not measured
