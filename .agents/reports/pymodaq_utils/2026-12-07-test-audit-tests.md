# Test audit: packages/pymodaq_utils/tests (run 2026-12-07-run-T-pymodaq_utils-028)

Backend: pyqt6 only. Result of the full run: 391 passed, 1 skipped, 51.98 s.

## Findings
- assertion-free: packages/pymodaq_utils/tests/config_test.py::test_import (lines 71-73) — body is only `from pymodaq_utils.config import (BaseConfig, Config, ConfigError, get_set_config_dir, USER, CONFIG_BASE_PATH, get_set_local_dir)`, no assert. It passes if the import works, so it checks nothing beyond import errors. A deletion needs decider-test-change; the same names are imported at the top of the module (not checked line by line).
- slow: packages/pymodaq_utils/tests/plugin_platforms_test.py::test_cli_fix_classifiers — 28.95 s in the full run; 15.0, 17.7, 20.0 s in three isolated reruns (15.6 s alone). The sibling test_cli_fix_classifiers_with_dynamic_classifiers takes 0.13 s in the full run. The cost is in this first call (it also emits a DeprecationWarning from `pymodaq_plugins_utils/__init__.py` and `move_utility_classes.py`, which shows that it imports installed plugin and pymodaq code). Cause not profiled (unverified).
- slow: packages/pymodaq_utils/tests/environment_test.py::TestPythonEnvironment::test_freeze — 14.18 s in the full run; 13.3, 13.7, 11.9 s in reruns. It calls `PythonEnvironment.from_freeze()` twice (a real `pip freeze`, lines 70-74). These two tests make about 43 of the 52 s of the folder.
- other: packages/pymodaq_utils/tests/environment_test.py::TestPythonEnvironment::test_freeze — flaky risk, no failure seen; passed 4 of 4 runs. Its own assertion message says it fails if a pip install runs at the same time, and it depends on the environment outside the test.
- other: coverage gaps, not test defects — serialize/serializer_legacy.py 0%, serialize/utils.py 0%, serialize/mysocket.py 0%, plugin_testing.py 0%, packages.py 24%, mysocket.py 64%. Total 78%.

## Commands run
- `HOME=$(mktemp -d) PYTEST_QT_API=pyqt6 QT_QPA_PLATFORM=offscreen pytest --durations=15 --cov=pymodaq_utils --cov-report=term -q -p no:cacheprovider` in packages/pymodaq_utils: 391 passed, 1 skipped, 78% coverage, two tests over 14 s, all others at most 0.13 s.
- An AST scan of `*_test.py` for test functions with no `assert`, `raises`, `warns` or `mock` token: two hits. test_import is a real hit. config_test.py::test_cache_key_includes_env_var (lines 359-363) is a false positive, because it calls `self._check_cache_key`, a helper that holds the asserts.
- 3 reruns of test_cli_fix_classifiers and test_freeze, then one rerun of test_cli_fix_classifiers alone, each with a new throwaway HOME: all passed, with the timings above.
- `grep skip` over the tests: 3 `pytest.skip` calls for missing docs or template (plugin_contract_test.py:26, plugin_extension_rules_test.py:138, plugin_platforms_test.py:126), plus a win32 skipif at config_schema_test.py:148. Which of these gave the 1 skip was not identified.

## Not checked
- The pyside6 backend (no run, so no teardown segfault data).
- Mutation survivors (mutmut was not run).
- Duplicates by body comparison, and the data/config_template.toml and conftest.py contents beyond their use.
- Why test_cli_fix_classifiers is slow (no profile).
- Whether the tests that need a real `pip freeze` or installed plugins would fail offline.
- Which test produced the 1 skip.
