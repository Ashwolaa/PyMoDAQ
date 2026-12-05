# Handoff: pymodaq_utils — 2026-12-05 (after /optimize-run, run 2026-12-05-run-T-pymodaq_utils-018)

## Done
- T-pymodaq_utils-017: PR #42 merged (docstring only).
- T-pymodaq_utils-018: branch agent/pymodaq_utils/test-quality/2026-12-05 pushed (0eb8914a2, 46 lines,
  tests only), awaiting pr-reviewer via /optimize-merge. conftest.py sets a temp PYMODAQ_CONFIG_DIR before any
  pymodaq_utils import (removed after the atexit saves); new `isolated_home` fixture for the three unset-var tests;
  test_get_set_config_dir and TestCopy use isolated_config_dir. No assertion changed. config.py untouched: the
  exit-time "Logging error" was the save guard warning into a closed stream; with saves allowed into the temp dir
  it no longer fires (guard still a no-op for plugin suites).

## Open findings (ranked)
1. `config.py:114-121` — system-dir fallback no longer covered (was only hit by writing into real HOME); needs a
   machine-independent test. [risk: low]
2. `--cov=pymodaq_utils.config` fails at collection (numpy reload), base too; use `--cov=pymodaq_utils`. [risk: low]
3. pymodaq_data/gui/pymodaq test suites still use real ~/.pymodaq (filed under pymodaq_data). [risk: medium]
4. task.py backend_checks keeps only the last 400 chars of a crash (pyside6-suite-abort-no-dump). [risk: low]

## Blocked
- T-016 blocked.
- T-019 waits for T-018 merged; T-020 waits for T-019's PR merged (arbiter, binding).

## Next step
- Human: `/optimize-merge T-pymodaq_utils-018`. Then T-019 (refactor, high risk) on a branch after the merge.
  T-021 is independent and can run any time.

## Evidence
- task.py checks: flake8 0, layering 3 passed, merge_gate lint OK (46 lines, product only)
- pyqt6: 354 passed, 1 skipped; pyside6: 354 passed, 1 skipped
- coverage config.py: 81% -> 81% (337 stmts, 63 missed both)
- ~/.pymodaq: identical content + mtime checksums before/after runs under both bindings
- report: .agents/reports/pymodaq_utils/2026-12-05-T-pymodaq_utils-018-test-agent.md
