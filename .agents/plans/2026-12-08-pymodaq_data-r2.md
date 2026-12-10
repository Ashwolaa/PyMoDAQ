# Plan: pymodaq_data — 2026-12-08 (r2, after the test audit T-pymodaq_data-006)
base commit: 71a6a9791   mode: run   scan: .agents/scans/pymodaq_data-926f0f1f3328.md (sha256 a86f2a669ca16cb538d5ccf8bf92ce0ad1bd9387bc9463aeeb5b7c2e3ff14381)

Open findings at planning time (findings.py list, verbatim keys): pymodaq_data:hyperspy-exporter-broken; tests:real-config-dir-other-packages; 17 test-audit findings from `.agents/reports/pymodaq_data/2026-12-08-test-audit-{tests,h5module_test}.md`.
Dropped by triage (closed): audit findings that are valid tests (swmr_test:314, helper-assert savers, `pytest.raises` tests), environmental skips (rdflib, matplotlib), serializer duplicates (decider-test-change: both pairs differ in inputs and checks, a deletion would be vetoed). Advisor items dropped: __init__/h5modules re-exports (public API), `append` F811 (@dispatch), vulture exc_*, B027, B007, complexity, jscpd, UP/I001.
Order rule (arbiter): T-014 before T-015, separate branches, never in parallel (both touch saving.py).

## T-pymodaq_data-007 Fix the hyperspy exporter (data.data list, axes are Axis objects)
- scope: pymodaq_data   specialty: refactor   risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/h5modules/exporters/hyperspy.py:57-112`, new test
- finding: pymodaq_data:hyperspy-exporter-broken
- conditions: use `data.data[0]`, build axes from `Axis` attributes, pass the array to `Signal*` (also fixes F841); keep `H5hspyExporter` and the names in utils.py; test stubs `hyperspy.api_nogui` through `sys.modules`, reloads the module and checks the exporter registers (the module swallows every exception); <= 300 lines
- verdicts: decider-compat-risk: approve — conditional on the above; decider-triage (2nd): approve — bug verified, one file
- status: done — PR #78 open, awaiting the human: registry risk is medium; plan risk is medium; touches tests: packages/pymodaq_data/tests/h5module_test/hyperspy_exporter_test.py

## T-pymodaq_data-008 Isolate pymodaq_data tests from the real ~/.pymodaq
- scope: pymodaq_data/tests   specialty: test-quality   risk: low
- files: new `packages/pymodaq_data/tests/conftest.py` (pattern of `pymodaq_utils/tests/conftest.py:10-19`)
- finding: tests:real-config-dir-other-packages (pymodaq_data part) and `tests/config_test.py (7 tests)|other`
- conditions: set PYMODAQ_CONFIG_DIR to a temp dir at conftest import time (config_test.py:3 builds `Config("data")` at import), then `get_set_local_dir.cache_clear()`; same counts as the audit (262 passed + 1 skipped; h5module_test 445 + 4 skipped) on pyqt6 and pyside6; config.py stays 100%; "Not saving config data under pytest" log gone
- verdicts: decider-compat-risk: approve — test only; decider-test-change: approve — nothing deleted, conditions above
- status: done — PR #72 open, awaiting the human: touches tests: packages/pymodaq_data/tests/conftest.py

## T-pymodaq_data-009 Real asserts for the two empty h5 low-level tests
- scope: pymodaq_data/tests   specialty: test-quality   risk: low
- files: `packages/pymodaq_data/tests/h5module_test/saving_test.py:84,148`
- finding: tests/h5module_test/saving_test.py::TestH5SaverLowLevel::test_add_string_array (line 84)|assertion-free; ...::test_incremental_group (line 148)|assertion-free
- conditions: assert node type, name, increment, attributes (not `is not None`); both backends; coverage of saving.py does not drop (lines ~480-499 now hit)
- verdicts: decider-compat-risk: approve; decider-test-change: approve — asserts only
- status: done — PR #73 open, awaiting the human: touches tests: packages/pymodaq_data/tests/h5module_test/saving_test.py

## T-pymodaq_data-010 Assert saved content in the two test_save smoke tests
- scope: pymodaq_data/tests   specialty: test-quality   risk: low
- files: `packages/pymodaq_data/tests/h5module_test/data_saving_test.py:675,806`
- finding: ...TestDataToExportSaver::test_save[tables|h5py] (line 675)|assertion-free; ...TestDataToExportExtendedSaver::test_save[tables|h5py] (line 806)|assertion-free
- conditions: assert node count, paths, shapes and values (the (5,10) data with two nav axes in the Extended test); keep the `add_data(..., INDEXES)` call; no assert only inside a `walk_nodes` loop; coverage does not drop
- verdicts: decider-compat-risk: approve; decider-test-change: approve
- status: done — PR #74 open, awaiting the human: touches tests: packages/pymodaq_data/tests/h5module_test/data_saving_test.py

## T-pymodaq_data-011 processeor_test.py collects 0 tests: make it real tests
- scope: pymodaq_data/tests   specialty: test-quality   risk: low
- files: `packages/pymodaq_data/tests/processeor_test.py:8-39`
- finding: tests/processeor_test.py (whole file)|other
- conditions: wrap in `test_*` functions with real asserts (sum shape and values against numpy), keep the factory builders/functions checks, drop only the prints; keep a collectable file name; process_to_scalar.py coverage stays >= 63%; `--collect-only` shows >= 1 test; nothing deleted
- verdicts: decider-compat-risk: approve (conditional); decider-test-change: approve
- status: done — PR #75 open, awaiting the human: touches tests: packages/pymodaq_data/tests/processeor_test.py

## T-pymodaq_data-012 Asserts in the TestPlotColor tests, seeded random
- scope: pymodaq_data/tests   specialty: test-quality   risk: low
- files: `packages/pymodaq_data/tests/plotting_utils_test.py:15-31`
- finding: ...TestPlotColor::test_get_item|assertion-free; ...::test_iter|assertion-free; ...::test_len|other
- conditions: read plotting/utils.py first, assert actual PlotColors behaviour (valid colour, same index same colour, array shape, iteration count == len); local `random.Random(<fixed>)` in test_len, not the global seed; coverage of plotting/utils.py (87%) does not drop
- verdicts: decider-compat-risk: approve (conditional); decider-test-change: approve
- status: done — PR #76 open, awaiting the human: touches tests: packages/pymodaq_data/tests/plotting_utils_test.py

## T-pymodaq_data-013 test_axis_index: let each parameter drive its own case
- scope: pymodaq_data/tests   specialty: test-quality   risk: low
- files: `packages/pymodaq_data/tests/data_test.py:702-715`
- finding: tests/data_test.py::TestDataWithAxesUniform::test_axis_index[-1], [0], [1], [3]|duplicate
- conditions: keep the ValueError (-1) and IndexError (axis index 2) cases; cases 0 and 1 assert `len(get_axis_from_index(i)[0]) == DATA2D.shape[i]`; run index 3 and assert the exception actually raised; data.py coverage (81%) does not drop
- verdicts: decider-compat-risk: approve (conditional); decider-test-change: approve with conditions
- status: done — PR #79 open, awaiting the human: touches tests: packages/pymodaq_data/tests/data_test.py

## T-pymodaq_data-014 Remove unused non-re-export imports
- scope: pymodaq_data   specialty: hygiene   risk: low
- files: `packages/pymodaq_data/src/pymodaq_data/h5modules/saving.py:7-26` (copy, dateutil.parser, Number, os, Iterable, deprecation_msg), `packages/pymodaq_data/src/pymodaq_data/h5modules/backends.py:12,16,19`
- conditions: in backends.py replace `from importlib import metadata` by `import importlib.metadata` (lines 707, 723 use `importlib.metadata.PackageNotFoundError`), update every `metadata.` call site, clears the F811 at :1331; keep Axis, DataToExport, DataWithAxes, `Invalid*`, `backends_available`, `browsing` (public); grep for importers before each removal; runs before T-015
- verdicts: decider-compat-risk: approve — 0 importers in repo, conditional; decider-triage (2nd): approve once amended (importlib.metadata); decider-arbiter: T-014 then T-015
- status: done — PR #71 merged (auto: low risk, approved by decider-compat-risk, decider-triage, reviewer approve, 13 lines, no tests/UI/API)

## T-pymodaq_data-015 Mutable default arguments to a None sentinel
- scope: pymodaq_data   specialty: hygiene   risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/data.py:2185,3545,3576,3606,3651`, `packages/pymodaq_data/src/pymodaq_data/h5modules/saving.py:298,310`
- conditions: parameter names and order unchanged; `None` becomes `[]` at the start of each method; in DataToExport (:3651) before the `isinstance(data, list)` check at :3660 so other non-lists still raise TypeError; add a test that a default is not shared between calls; starts after T-014 is merged; adds its own import if needed
- verdicts: decider-compat-risk: approve (conditional); decider-triage (2nd): approve — shared list is real (data.py:2208); public signature, so proposed
- status: done — PR #77 open, awaiting the human: registry risk is medium; plan risk is medium; reviewer: public_api yes; touches tests: packages/pymodaq_data/tests/mutable_defaults_test.py

## T-pymodaq_data-016 register_exporter: stop `return` in `finally` swallowing everything
- scope: pymodaq_data   specialty: hygiene   risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/h5modules/utils.py:25-40`, test
- conditions (redraft after veto of the plain removal): per module `except Exception` with `logger.exception`, then `return exporters` after the try; a broken third-party `pymodaq.h5exporters` plugin must not stop the import of pymodaq_data (register_exporters runs at import, `__init__.py:34`); `exporter_test.py:18` stays green; test with a failing module
- verdicts: decider-compat-risk: veto as drafted, approve the redraft; decider-triage (2nd): needs-change, same redraft
- status: done — PR #80 open, awaiting the human: registry risk is medium; plan risk is medium; a decider vetoed or blocked it in the plan; plan shows 0 approving decider(s), 2 needed; touches tests: packages/p

## T-pymodaq_data-017 FileCopier.copy: per-destination lock
- scope: pymodaq_data   specialty: refactor   risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/h5modules/file_copy.py:264-290` (+ `_listeners` lock `:187-193`), test
- conditions: timer `_run`, `retry_pending_in_thread` (:385) and atexit flush can write the same `.part`; lock per destination guarded by a dict lock; `copy()` signature and public names unchanged; waiting for in-flight timers in `flush` (:225-232) only if the diff stays <= 300 lines and with a timeout (flush runs at exit, an unreachable destination must not hang); race is unmeasured
- verdicts: decider-compat-risk: approve (conditional); decider-triage (2nd): approve, scope trim
- status: proposed
