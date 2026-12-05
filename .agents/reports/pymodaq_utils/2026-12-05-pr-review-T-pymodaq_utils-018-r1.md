verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq_utils-018 r1 (run 2026-12-05-merge-T-pymodaq_utils-018-r1)
Branch `agent/pymodaq_utils/test-quality/2026-12-05`, diff `dev_agent...branch`: 2 test files, +41/-5.

## Checks
1. Task match / drift: only `packages/pymodaq_utils/tests/conftest.py` and `config_test.py` changed; config.py
   untouched (plan allowed it only with a repro, none needed). No reformatting of untouched lines.
   `merge_gate.py lint`: LINT OK, 46 changed lines, product files only, trailers present.
2. Correctness:
   - conftest.py:10-12 sets PYMODAQ_CONFIG_DIR before any pymodaq_utils import; no `pytest11` entry point and no
     parent conftest imports pymodaq_utils earlier (checked pyproject files and `git ls-files`), so the config
     singletons and their cached `config_path` (config.py:434) resolve inside the session folder.
   - conftest.py:12 rmtree registered before the configs' `atexit.register(self.save)` (config.py:358): LIFO, so
     it runs after the saves. Verified: no `/tmp/pymodaq_utils_tests_config_*` left after the runs.
   - conftest.py:37-52 `isolated_home`: HOME/USERPROFILE + `CONFIG_BASE_PATH` monkeypatched, cache cleared before
     and after; `_get_set_local_dir` (config.py:125-131) reads `Path.home()` and the module global at call time,
     so the unset-var tests resolve to tmp folders.
   - `isolated_config_dir` fixture kept unchanged.
3. Behaviour / API: tests only; no public name, signature, default or library behaviour changed.
4. Tests: all existing assertions kept (diff = 2 `usefixtures` decorators + 3 fixture args); override tests
   TestConfigDirOverride / TestConfigSaveGuard kept. No bug fix in library code, so fails-without-fix is n/a.
   My run of the branch's tests (exported with git archive, dev_agent source = branch source) with a throwaway
   HOME: pyqt6 + xdist -n 1: 354 passed, 1 skipped; pyside6 without xdist: 354 passed, 1 skipped, 0 "Logging error";
   the throwaway HOME stayed empty, `/etc/.pymodaq` absent. Temp copy removed, `git status` clean.
   Coverage: config.py 81% before and after per the specialist report (unverified by me); lines 114-121
   (`get_set_path` PermissionError fallback) are no longer covered, which was environment-dependent and wrote into
   the real home; the report proposes a dedicated test.
5. Docs / docstrings: conftest comments and the `isolated_home` docstring match the code.

## Findings
none blocking.
- note: conftest.py:12 on Windows `rmtree(ignore_errors=True)` may leave the session folder if a log file in it is
  still open at exit (unverified, not tested on Windows); harmless leftover in the temp dir.

outside: packages/pymodaq_utils/src/pymodaq_utils/config.py:get_set_path|permissionerror-fallback-untested | PermissionError fallback (config.py:114-121) has no deterministic test now that the suite no longer hits /etc
outside: packages/pymodaq_data/tests:real-config-folder|isolation-only-in-utils | pymodaq_data/gui/pymodaq suites still write to the real ~/.pymodaq (unverified, from specialist report)

summary: The pymodaq_utils test suite now runs in a session-wide temporary PYMODAQ_CONFIG_DIR, and the tests that unset it use a temporary HOME and system folder, so a run never touches the real ~/.pymodaq; no assertion changed.
