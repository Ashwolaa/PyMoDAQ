# T-pymodaq_utils-018 test-agent report (run 2026-12-05-run-T-pymodaq_utils-018)

Branch `agent/pymodaq_utils/test-quality/2026-12-05`, commit `0eb8914a2` (base `22d60c7f6`).
Files: `packages/pymodaq_utils/tests/conftest.py` (+36/-2), `packages/pymodaq_utils/tests/config_test.py` (+5/-3). 46 changed lines.
`config.py` NOT touched (see "Exit-time logging error" below).

## What changed
- conftest.py, module level, before any pymodaq_utils import: `tempfile.mkdtemp()` -> `PYMODAQ_CONFIG_DIR`;
  `atexit.register(shutil.rmtree, dir)` registered first, so (LIFO) it runs after every config's atexit save;
  then `get_set_local_dir.cache_clear()`. Module level is required: importing `pymodaq_utils` instantiates
  `GlobalConfig`/`Config` (logger.py, utils.py, environment.py, `__init__`) and creates the log folder, which happens
  before any `pytest_configure` hook of the conftest. Each xdist worker gets its own folder.
- `isolated_config_dir` fixture kept unchanged. New `isolated_home` fixture: HOME/USERPROFILE -> `<tmp>/home`,
  `config.CONFIG_BASE_PATH` -> `<tmp>/system_base`, cache cleared before and after.
- config_test.py: `test_get_set_config_dir` and `TestCopy` get `usefixtures('isolated_config_dir')` (per-test folder,
  no sharing); the three tests that unset the variable (`test_unset_keeps_default_paths`, `test_save_skipped_under_pytest`,
  `test_save_skipped_on_exit_path`) take `isolated_home`.

## Justification / assertions kept (hard rule 2)
No test deleted, skipped or weakened; no assertion line changed (diff = 2 decorators + 3 signatures). Only the write
location changes. Override tests TestConfigDirOverride / TestConfigSaveGuard all kept and passing. The unset-var tests
still check the default paths: `Path.home()` and `CONFIG_BASE_PATH` resolve to the temp ones, and the assertion reads
both at run time. The three unset-var tests were also run alone in a fresh process (worst case: CustomConfig0 created
inside them): 3 passed, ~/.pymodaq unchanged.

## Results (full suite, from packages/pymodaq_utils, `-p xdist -n 1 --max-worker-restart=10`, QT_QPA_PLATFORM=offscreen)
| binding | result | "Logging error" at exit |
|---|---|---|
| base 22d60c7f6, pyqt6 (throwaway HOME) | 354 passed, 1 skipped | 2-6 per run |
| after, PYTEST_QT_API=pyqt6 | 354 passed, 1 skipped | 0 |
| after, PYTEST_QT_API=pyside6 | 354 passed, 1 skipped | 0 |
| after, pyside6 without xdist | 354 passed, 1 skipped | 0 |
flake8 blocking set: 0.

## ~/.pymodaq unchanged (real HOME, both bindings)
Before and after each run: 158 files, 32 dirs, content sha256 `d6eec4dc1e3b...1f365f20`,
mtime+size+path sha256 `497184d06bbd...a52ccef`, newest file `log/pymodaq.log` 2026-12-05 17:10 (before all runs).
Identical for before/after pyqt6 (17:33:13/17:33:26), pyside6 (17:33:26/17:33:42) and the coverage runs.
System folder `/etc/.pymodaq`: absent before and after. Session folders `/tmp/pymodaq_utils_tests_config_*`: none left.
Baseline (base commit, throwaway HOME) wrote config.toml, utils.toml, test.toml and log/pymodaq.log into `$HOME/.pymodaq`
and tried `/etc/.pymodaq` (PermissionError fallback to home): that is the leak this task removes.

## Coverage of config.py (`--cov=pymodaq_utils --cov-report=term-missing`, pyqt6, xdist)
- before (22d60c7f6): 337 stmts, 63 missed, 81%
- after (0eb8914a2): 337 stmts, 63 missed, 81% -> not lower.
- moved lines: now covered 432 and 617 (`dict_to_add_to_user`, the user file is created in the fresh folder);
  now missed 114-121 (`get_set_path` PermissionError fallback), which was covered only because `/etc` is not writable
  on this machine (environment-dependent, and a write into the real home). A dedicated test with a read-only base
  folder would cover it deterministically: proposal, not done here (out of task).
- The literal `--cov=pymodaq_utils.config` form fails on base AND after (see finding 1), so it cannot be compared.

## Exit-time logging error (config.py:477-487 left alone)
Repro (base): `Logging error ... ValueError: I/O operation on closed file`, call stack `config.py:489 save ->
logging.warning('Not saving config utils under pytest ...')` from the atexit save, plus `get_set_path` warning from
`_delete_config_files` at exit. Cause: the guard refuses because no isolated folder is set, and the root-logger
warning goes to a stream pytest closed. With the session folder the guard allows the save (it lands in the temp
folder, removed afterwards), so no warning is emitted: 0 occurrences in all four runs. No library edit needed; the
guard keeps its no-op behaviour for plugin suites without PYMODAQ_CONFIG_DIR.

## Findings outside the task (findings.py refuses on agent branches: file from dev_agent)
1. key `pymodaq_utils/tests:cov-submodule-numpy-double-import`, kind run: `pytest --cov=pymodaq_utils.config` from
   packages/pymodaq_utils fails collection with 10 errors `ImportError: cannot load module more than once per process`
   (numpy), rc=2, also on the base commit, with and without xdist; `--cov=pymodaq_utils` works.
2. Proposal: deterministic test of the `get_set_path` PermissionError fallback (config.py:114-121), see coverage.
3. The isolation lives only in pymodaq_utils/tests/conftest.py; the other packages' suites (pymodaq_data, pymodaq_gui,
   pymodaq) still use the real ~/.pymodaq unless their checks run with a throwaway HOME (grill direction item 5).
