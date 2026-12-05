verdict: approve
public_api: yes
behaviour_change: no
fails_without_fix: yes

# PR review T-pymodaq_data-005 r1 (run 2026-12-05-merge-T-pymodaq_data-005-r1)
Branch: agent/pymodaq_data/hygiene/2026-12-05-restore-module-names (1 commit 65cebddfb, 17 changed lines)

## Findings
None blocking.

## Checks
1. Task match / drift: diff is exactly the two plain imports plus one new test file. No reformat, no other lines touched.
   `merge_gate.py lint`: LINT OK (17 changed lines, product files only, trailers present).
   - packages/pymodaq_data/src/pymodaq_data/data.py:42 `from pymodaq_data import ureg  # noqa: F401` restores the binding
     upstream/dev has at data.py:41 (`from pymodaq_data import Q_, ureg, Unit`), removed by 72bfaec57 (PR #16).
     Separate line instead of re-joining line 41 keeps the noqa scoped; acceptable.
   - packages/pymodaq_data/src/pymodaq_data/h5modules/exporter.py:15 `from pymodaq_data.h5modules.backends import H5Backend  # noqa: F401`
     restores upstream/dev exporter.py:15 (`import H5Backend, Node`).
2. Plan conditions: plain imports with `# noqa: F401` yes; no `__getattr__` shim, no deprecation yes; data_saving.py untouched yes;
   ABCMeta/Type not restored yes; test asserts `is` identity against `pymodaq_data.ureg` and
   `pymodaq_data.h5modules.backends.H5Backend`, no pytest.warns yes.
3. Correctness: `pymodaq_data.ureg` is bound in `pymodaq_data/__init__.py:22` before any submodule import of data.py
   (same import as the existing `Q_, Unit` on line 41, so no new circular-import risk). backends was already imported by exporter.
4. Behaviour/API: public_api yes because two importable module names are re-added (restoring the upstream/dev API, not changing it);
   no signature, default, exception or warning changes. behaviour_change no.
5. Tests: packages/pymodaq_data/tests/reexports_test.py copied as reexports_review_tmp_test.py and run against dev_agent code
   (PYTEST_QT_API unset, offscreen): both tests FAIL (AttributeError) -> fails without fix. File removed, git status clean.
   Passing on the branch and the pyqt6/pyside6 + layering runs: reported green by the caller, not re-run by me (unverified).
6. Docs: commit message and test docstring claims match the code.

summary: Re-binds `ureg` in pymodaq_data.data and `H5Backend` in pymodaq_data.h5modules.exporter (dropped as unused in PR #16) with plain noqa imports, plus an identity test that fails without the fix.
