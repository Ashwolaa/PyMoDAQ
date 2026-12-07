# Handoff: pymodaq_utils — 2026-12-07 (/optimize-merge T-pymodaq_utils-024)

## Done
- T-pymodaq_utils-022, -023 merged earlier (PRs #63, #64).
- T-pymodaq_utils-024 (opt-in `config_schema_version` / `config_migrations` on BaseConfig): rebased on dev_agent, pr-reviewer r3 verdict approve (all 4 r2 findings fixed, new test fails without the fix), PR #65 opened and CI green (compile-doc, tests-utils, typing).

## Blocked / waiting
- PR #65 waits for the human: registry risk high, plan risk high, reviewer public_api yes, touches tests (config_schema_test.py, new file).
- T-025 (docs) waits for 024 to merge. It must say that migrations also run on the sparse user file, so they must tolerate missing keys (from the r3 review).
- T-026 vetoed as scoped.

## Next step
Human reviews and merges PR #65 (https://github.com/Ashwolaa/PyMoDAQ/pull/65). Then /optimize-run T-pymodaq_utils-025.
Optional nit from the review: config.py:555 docstring should read "None if no value was reset and no migration ran".
