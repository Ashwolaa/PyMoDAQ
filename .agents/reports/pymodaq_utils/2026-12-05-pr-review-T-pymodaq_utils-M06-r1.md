verdict: approve
public_api: yes
behaviour_change: yes
fails_without_fix: yes

# pr-review T-pymodaq_utils-M06 r1 (branch agent/pymodaq_utils/refactor/2026-12-04, head fc102b6fd)
Run: 2026-12-05-merge-T-pymodaq_utils-M06-r1. No previous review report.

## 1. Task match and drift
- packages/pymodaq_utils/src/pymodaq_utils/plugin_checks.py:10-12, plugin_rules.py:10-12, plugin_scaffold.py:10-12: deprecation_msg called before the `sys.modules` swap, as the task asks. No other line touched.
- packages/pymodaq/pyproject.toml:102: `check_plugin` now points at `pymodaq_utils.plugin_tools.checks:main` (exists, checks.py:631). Task said line 76; the entry is at 102, same entry.
- docs/src/developer_folder/legacy_to_current.rst:371-406: verified generated, not hand-written: the generator run on dev_agent code differs from the dev_agent file only by the `pymodaq_utils.packages` section (the deprecation in packages.py:178 was already in the code, the committed page was stale); the branch page = that output + the three new shim entries. The `packages` section is therefore a regeneration catch-up, not drift (hard rule 3 respected).
- packages/pymodaq_utils/tests/plugin_contract_test.py:39-55: the new warning test the task asks for.
- `merge_gate.py lint`: LINT OK, 66 changed lines, product files only, trailers present.

## 2. Correctness
- deprecation_msg (warnings.py:7) = warnings.warn(DeprecationWarning, stacklevel=3). Checked with the branch shim imported from a user script: the warning is attributed to the importer's line (importlib frames skipped) and the alias still resolves to plugin_tools.checks (`is` -> True).
- Callers of the old paths in packages/: only the alias tests (plugin_contract_test.py:35 and the new test). No product code imports them; the console script was the only user and is repointed, so `check_plugin` does not emit the warning.
- Root pyproject.toml ignores DeprecationWarning under pytest; the new test overrides with simplefilter('always') inside catch_warnings, so it is effective. It pops and restores sys.modules entries, no leak to other tests.

## 3. Behaviour and API
- No name, signature, default or return value changes. A DeprecationWarning is now emitted on import of three public modules (pymodaq_utils.plugin_checks / plugin_rules / plugin_scaffold) and by `python -m pymodaq_utils.plugin_*`: a public warning change, hence public_api: yes. This is the hard-rule-1 shim the docstrings already promised (deprecated in 5.3.5); goes to the human per profile.
- `check_plugin` console script target changes; same function object, same behaviour.

## 4. Tests
- Branch test file copied as plugin_contract_review_tmp_test.py, run on dev_agent code (pyside6 default, offscreen): 1 failed (test_old_module_paths_emit_one_deprecation_warning, AssertionError: no warning), 5 passed. Temp file deleted, `git status` clean.
- Asserts the exact message list (one warning per module, exact text) and the alias identity.
- Branch-side pass: reported by caller (pyqt6 and pyside6 suites green), not re-run here.

## 5. Docs and docstrings
- Messages in the rst match the code strings exactly. Shim docstrings (`deprecated:: 5.3.5`) unchanged and now true. plugin_tools/__init__.py:10 ("still work") remains true.

## Notes (not blocking)
- `ruff format` advisory not run (advisory only).

summary: The three moved plugin_tools alias modules now emit deprecation_msg on import (with a test that fails without it), check_plugin points at plugin_tools.checks, and legacy_to_current.rst is regenerated (also picking up the already-present packages.get_entrypoints deprecation).
