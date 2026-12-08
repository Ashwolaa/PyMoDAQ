verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq_data-008 r1 (merge run 2026-12-09-merge-T-pymodaq_data-008-r1)

Branch `agent/pymodaq_data/test-quality/2026-12-09`, one commit 9705d3aa6, base `dev_agent`.
Diff: one new file `packages/pymodaq_data/tests/conftest.py` (+16 lines). No product source touched.

## Choices and why
- **Where**: a new top-level `packages/pymodaq_data/tests/conftest.py`, not a fixture inside `config_test.py` and not
  in `h5module_test/conftest.py`. The top-level conftest is loaded by pytest before every test module of the package,
  including `config_test.py`, which builds `Config("data")` at import time (line 3); a fixture would run too late. The
  task block names this file and asks for the pattern of `pymodaq_utils/tests/conftest.py:10-19`.
- **When**: `PYMODAQ_CONFIG_DIR` is set at conftest import time, before the first `pymodaq_utils` import, then
  `get_set_local_dir.cache_clear()` drops any path cached earlier. This is the task condition and the same order as
  the pymodaq_utils conftest; setting it in a session fixture would come after collection, too late for the import.
- **Session-wide, one temp folder** (`tempfile.mkdtemp(prefix='pymodaq_data_tests_config_')`), removed by an `atexit`
  hook registered first so that it runs last (LIFO), after the `atexit` saves of the Config singletons
  (`pymodaq_utils/config.py:452`). Alternative: pytest's `tmp_path_factory`, which is not available at import time.
- **Left out**: the opt-in fixtures of the pymodaq_utils conftest (`isolated_config_dir`, `isolated_home`) are not
  copied: no pymodaq_data test needs them; `import pytest` is therefore not needed either.
- **What a reader could wrongly expect**: this does not change how pymodaq_data reads its config; tests now read the
  template defaults in a fresh folder instead of the owner's `~/.pymodaq` (config_test.py asserts only structure, so
  results are the same). A run that imports pymodaq_utils before the conftest (e.g. `--cov=pymodaq_data.config`,
  module form) is not isolated; CI uses `--cov=pymodaq_data` (tests-data.yml:90), which I checked is isolated.

## Checks (all verified unless marked)
1. Task match / drift: exactly the file and conditions of the task block; nothing else. `merge_gate.py lint`:
   `LINT OK ... 16 changed lines, product files only, trailers present`.
2. Correctness: `get_set_local_dir` reads `PYMODAQ_CONFIG_DIR` (config.py:138-159), `cache_clear` is exposed
   (config.py:159). Comment claims match the code (atexit save at config.py:452, config_test.py:3 import-time Config).
3. API/behaviour: test-only file, no public name touched.
4. Tests (run from a temporary detached worktree of the branch, code from the dev_agent editable install, removed after;
   `git status` clean): tests excl. h5module_test 262 passed + 1 skipped on pyqt6 and pyside6; h5module_test
   445 passed + 4 skipped on both; full 707 passed + 5 skipped. `pymodaq_data/config.py` 100% with `--cov=pymodaq_data`.
   "Not saving config ... under pytest" warnings: present on dev_agent (config_test.py run), absent on the branch.
   `~/.pymodaq` config files and log not modified by any branch pytest run (mtime snapshot before/after).
   Not a bug fix: fails_without_fix n/a.
5. Docs: none changed; the inline comment is accurate.
flake8 E9,F63,F7,F82 on the file: 0.

## Findings
None.

outside: packages/pymodaq_utils/src/pymodaq_utils/config.py:BaseConfig|tmp config dir recreated after atexit rmtree | Session temp config folders (`pymodaq_{data,utils}_tests_config_*`, user/config/*.toml) sometimes stay in /tmp after a run (seen after a full `--cov` run; root cause unverified, possibly a save/`__del__` recreating the folder after the rmtree)

summary: Adds a pymodaq_data tests conftest that points PYMODAQ_CONFIG_DIR to a session temp folder before any import, so the test suite no longer reads or writes the real ~/.pymodaq (same pattern as pymodaq_utils).
