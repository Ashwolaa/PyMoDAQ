verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq_utils-023 r1 (run 2026-12-07-merge-T-pymodaq_utils-023-r1)
Branch: agent/pymodaq_utils/refactor/2026-12-07-reconcile-on-load (1 commit fd6347ecf, 31 added lines, 2 files)

## 1. Task match and drift
- packages/pymodaq_utils/src/pymodaq_utils/config.py:428 `BaseConfig.__init_subclass__` resets `_reconcile_on_load` to False unless the subclass sets it in its own `__dict__`: exactly what the task asks ("set in the class's own body", no hard-coded class list).
- No drive-by edits, no reformatting; specialty refactor; diff limited to the two files in the task block.
- `merge_gate.py lint`: LINT OK (31 changed lines, product files only, trailers present).

## 2. Correctness
- The four core classes set the flag in their own body (verified): pymodaq_utils/config.py:746, pymodaq_data/config.py:11, pymodaq_gui/config.py:11, pymodaq/utils/config.py:66; they stay on.
- `super().__init_subclass__(**kwargs)` is kept, so a cooperative chain is not broken; the metaclass (ConfigSingleton) does not define `__init_subclass__`, no conflict.
- Other subclasses in the repo (config_test.py CustomConfig0/1, CustomPymodaqConfig, pymodaq_gui tests, plugin_configs_test.py, tree_toml_test.py) either subclass BaseConfig (already False) or Config (CustomPymodaqConfig, now False). Branch config_schema_test.py + config_test.py run against the branch code: 60 passed, so no CustomPymodaqConfig test relies on reconcile.
- `make_config` in config_schema_test.py:21 sets the flag in its own body, so the T-019/T-020 tests keep reconciling (verified by the passing run).

## 3. Behaviour and API
- `_reconcile_on_load` is private; no public name, signature, default or exception changes.
- behaviour_change yes (intended): a subclass of a core Config (plugin-style) no longer reconciles its files on load, i.e. back to pre-#50 behaviour for plugins, as the task and the grill direction require.

## 4. Tests
- New test packages/pymodaq_utils/tests/config_schema_test.py:51 checks the class flag (inherited off, own-body opt-in on, Config still on) and that a loaded plugin-style subclass keeps a retyped value with no backup (exact asserts).
- Run under [tools].env against dev_agent code as config_schema_review_tmp_test.py: the new test FAILS (`assert PluginConfig._reconcile_on_load is False`, got True); the 19 others pass. Temp file deleted, `git status` clean.
- Lines 51-73 of the test: tests 46-48 unchanged (condition met).

## 5. Docs and docstrings
- The BaseConfig attribute comment (config.py:426) and `load` docstring ("core configs only") remain true. New inline comment accurate.

## Notes (non-blocking)
- packages/pymodaq_utils/tests/config_schema_test.py:74 three blank lines before the next test (flake8 E303, not in the blocking selection); a one-line fix if the branch is touched again.
- config.py coverage: unverified (not measured); the new branch is covered by the new test.

summary: Config subclasses no longer inherit the reconcile-on-load switch (only classes that set it in their own body, i.e. the four core configs, reconcile), with a test that fails on the old code.
