# Plan: pymodaq_data — 2026-12-05
base commit: 330eafa91   mode: run
scan: .agents/scans/pymodaq_data-b4ac15ddfea2.md (sha256 4730a1ae1a44d1d475c173413034cc854537ee9e9ae6f90a504f63c6a4863dc1)
Advisor opinions, open findings (verbatim) and triage: .agents/reports/pymodaq_data/2026-12-05-plan-advisors.md
Order (decider-arbiter, binding): T-002, then T-003 (branch after T-002 merged), then T-005 (after T-003 merged); separate PRs. T-004 independent.
Findings not turned into tasks: `pymodaq_data:hyperspy-exporter-broken` (needs a fix design, left open); `pymodaq_utils:h5-entrypoint-groups-unchecked` (pymodaq_utils scope, left open).
Dropped: F811 append (@dispatch overloads, data.py:4255-4277); B007 (cosmetic, hard rule 5); backends.py importlib.metadata (used :708,:724); B012 utils.py:31-32 (deliberate); B006 (public signatures, no bug found); file_copy double hashing (integrity check), listener/JSON locks (low value); jscpd/radon (over cap); undocumented public names (owner's call); B028 sites only via T-003.

## T-pymodaq_data-002 Unhandled ufunc operand gives NotImplemented instead of a confusing TypeError
- scope: pymodaq_data   specialty: hygiene
- risk: low
- files: `packages/pymodaq_data/src/pymodaq_data/numpy_func.py:46-47`, `packages/pymodaq_data/src/pymodaq_data/data.py:1217` (pattern as `data.py:1230`); new test in `packages/pymodaq_data/tests`
- finding: pymodaq_data:numpy_func-returns-notimplemented; numpy_func-47
- conditions: `numpy_func.py:47` `raise NotImplementedError(...) from err`; `data.py:1217` catches only NotImplementedError and returns NotImplemented (user error stays TypeError); leave `data.py:1213` untouched; test must fail on current code (assert helper raises / `__array_ufunc__` returns NotImplemented, plus TypeError on `np.add(dwa, object())`); only additions to tests; pyqt6 + pyside6
- verdicts: decider-compat-risk: approve — no name change, error stays TypeError, low; decider-test-change: approve — test addition only, low; arbiter: first
- status: done — PR #46 open, awaiting the human: reviewer: public_api yes; touches tests: packages/pymodaq_data/tests/data_test.py

## T-pymodaq_data-003 Remove dead statements and add stacklevel to warnings
- scope: pymodaq_data   specialty: hygiene
- risk: low
- files: `packages/pymodaq_data/src/pymodaq_data/data.py:1755` (bare `self.shape`), `packages/pymodaq_data/src/pymodaq_data/h5modules/backends.py:348` (unreachable pass), `data.py:1502,1505,1566,1881,1913,1918,2070,2075` (stacklevel=2)
- finding: pymodaq_data:bugrisk-unverified-batch
- conditions: `hyperspy.py:57` NOT in this task (not dead: exporter is broken, filed as pymodaq_data:hyperspy-exporter-broken); PR text must not claim stacklevel points at user code for 1502,1505,1566,1881 (private helpers); no test asserts warning location; confirm `shape` property has no side effect before deleting 1755; no reformat
- verdicts: decider-compat-risk: approve — no public name touched, low; decider-triage (2nd): approve — verified, low, hyperspy line excluded; arbiter: after T-002
- status: done — PR #43 merged (auto: low risk, approved by decider-compat-risk, decider-triage, reviewer approve, 18 lines, no tests/UI/API)

## T-pymodaq_data-004 file_copy timer race: a fired timer pops a newer one
- scope: pymodaq_data/h5modules   specialty: refactor
- risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/h5modules/file_copy.py:318-324` (context `:216-223`), `packages/pymodaq_data/tests/h5module_test/file_copy_test.py`
- finding: pymodaq_data:file-copy-timer-race
- conditions: identity check only (`self._timers.get(path) is threading.current_thread()`; if a newer timer replaced it, return without copying); no per-path lock; `_run`/`from_timer` signatures and flush() behaviour unchanged; deterministic test (stub thread / patched Timer / Event, no sleep), fails before fix, passes 20x in a row, cancels timers at teardown; rest of file_copy_test unchanged, coverage not lower; pyqt6 + pyside6
- verdicts: decider-compat-risk: approve — private names only, medium; decider-test-change: approve — adds test only, medium
- status: done — PR #47 open, awaiting the human: registry risk is medium; plan risk is medium; touches tests: packages/pymodaq_data/tests/h5module_test/file_copy_test.py

## T-pymodaq_data-005 Restore module names PR #16 removed (ureg, H5Backend)
- scope: pymodaq_data   specialty: hygiene
- risk: low (public API restore)
- files: `packages/pymodaq_data/src/pymodaq_data/data.py:41` (add `ureg`), `packages/pymodaq_data/src/pymodaq_data/h5modules/exporter.py:14` (add `H5Backend`), new test in `packages/pymodaq_data/tests`
- finding: pymodaq_data:removed-reexports-pr16
- conditions: plain imports with `# noqa: F401`, no `__getattr__` shim, no deprecation (owner's call); data_saving.py part dropped (still bound at data_saving.py:19); leave ABCMeta/Type out; test asserts `is` identity with `pymodaq_data.ureg` and `pymodaq_data.h5modules.backends.H5Backend`, no pytest.warns; no reformat; layering_test + suite under pyqt6 and pyside6
- verdicts: decider-compat-risk: approve — plain imports undo the API change exactly, low; decider-test-change: approve (round 2, after round 1 approved the shim version) — test addition only; arbiter: after T-003
- status: done — PR #48 open, awaiting the human: reviewer: public_api yes; touches tests: packages/pymodaq_data/tests/reexports_test.py
