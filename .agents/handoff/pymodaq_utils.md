# Handoff: pymodaq_utils — 2026-12-07 (/optimize-run T-pymodaq_utils-024 refused rework r3)

## Done
- Nothing built. `task.py start` refused a further rework: review findings went 4 -> 4 (r1 -> r2), not converging after two rounds (rework rule). Plan status set to `blocked — review: still failing, for the human`.
- T-022 and T-023 are merged (registry: PRs #63, #64). Branch agent/pymodaq_utils/refactor/2026-12-07-config-schema-version stays pushed at 6356422cc (183 lines, lint ok).

## Open findings (r2 review, .agents/reports/pymodaq_utils/2026-12-07-pr-review-T-pymodaq_utils-024-r2.md)
1. `config.py:622` — progress only over `results`: both files deleted + version bump leaves old snapshot version, next start migrates fresh files [risk: high, data]
2. `config.py:429-430` — docstring "file left unchanged" is wrong: check_config still adds missing template keys [low]
3. `config.py:553-554,579` — docstrings incomplete (False on migration raise, warning lists migrations, snapshot rewritten on version rise) [low]
4. `config_schema_test.py:331` — 125-char line (limit 120) [low]

## Blocked
- T-pymodaq_utils-024: needs the human to either allow one more rework round (items 1-4 are small and precise) or take over. T-025 (docs) waits for 024. T-026 vetoed as scoped.

## Next step
Owner decision on 024; if a rework is allowed, /optimize-run T-pymodaq_utils-024 with the four items above, then /optimize-merge.
