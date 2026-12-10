# Plan: pymodaq_data — 2026-12-10 (focus: open findings into tasks)
base commit: a71c82dfc   mode: run   scan: .agents/scans/pymodaq_data-07e4e6d7c8f0.md (sha256 0c4f1edebf8647364c323f300544c6e8d7f880963e711e19245c05c5852ccecb)

Open findings at planning time (findings.py list --scope pymodaq_data --status open, verbatim):
- pymodaq_data:hyperspy-utils-stubs — exporters/utils.py stubs (seen 1x)
- packages/pymodaq_data/src/pymodaq_data/h5modules/utils.py:extract_axis — stubs unused (seen 3x)
- packages/pymodaq_data/src/pymodaq_data/h5modules/exporters/hyperspy.py:H5hspyExporter.export_data — Data1D/2D without axes -> BaseSignal, unverified (seen 3x)
- packages/pymodaq_utils/src/pymodaq_utils/config.py:BaseConfig|tmp config dir recreated after atexit rmtree (seen 1x)
- packages/pymodaq_data/src/pymodaq_data/h5modules/saving.py:H5SaverLowLevel.add_incremental_group|substring type match (seen 1x)
- packages/pymodaq_data/src/pymodaq_data/h5modules/data_saving.py:DataExtendedSaver|nan-fill-int-cast (seen 1x)
- pymodaq_data:argmean-argstd-nav-axis (seen 1x)
- packages/pymodaq_data/src/pymodaq_data/plotting/utils.py:PlotColors.check_color|and-should-be-or (seen 1x)
- packages/pymodaq_data/src/pymodaq_data/data.py:DataUniform.get_shape_from_index (seen 2x)

Dropped by triage: stubs in h5modules/utils.py (public names, compat forbids removal; the unused hyperspy.py:16 import can join a later hygiene PR with the `_` loop-variable renames), hyperspy BaseSignal export (unverified, needs a repro first), add_incremental_group substring match (no repro). The tmp config dir finding belongs to pymodaq_utils and stays open for that scope.
Advisor items not tasked: __init__/h5modules/saving.py re-exports (public), F811 append (multipledispatch), B027, vulture exc_*/ignored and the 60-79% list, UP*, radon hotspots (need characterization tests first), PlotterBase docstring and data_objects.rst:40 (docs, later batch), file_copy.py perf items (unmeasured).
Out of scope, new finding to file: data.py:1674 `get_axis_from_index` has the same `>` (behaviour change, needs own task and compat check).
T-pymodaq_data-017 (see plan 2026-12-08-pymodaq_data-r2.md) stays proposed, unchanged; the `self.enabled` read outside the lock at file_copy.py:176 may join it.
Order: the four tasks touch different files (data.py, plotting/utils.py, saving.py, process_to_scalar.py); no arbiter needed. Suggested order by value: T-021, T-020, T-018, T-019.

## T-pymodaq_data-018 get_shape_from_index: `>` to `>=` (DataUniform and DataSpread)
- scope: pymodaq_data   specialty: hygiene   risk: low
- files: `packages/pymodaq_data/src/pymodaq_data/data.py:1869`, `:2045`, `packages/pymodaq_data/tests/data_test.py:723-732`
- finding: packages/pymodaq_data/src/pymodaq_data/data.py:DataUniform.get_shape_from_index
- conditions: only the two comparisons change, plus an added `pytest.raises(IndexError, match='does not correspond')` for index == ndim (DataUniform and a DataSpread case, else record DataSpread coverage as unverified); existing -1 and 2 assertions untouched; show the new test fails on the old `>`; coverage not lower; no reformatting
- verdicts: decider-compat-risk: approve — same exception type, only the message changes, 0 plugin users; decider-test-change: approve — test added only, conditions above
- status: done — PR #81 open, awaiting the human: touches tests: packages/pymodaq_data/tests/data_test.py

## T-pymodaq_data-019 PlotColors.check_color: reject a wrong-length colour (warn first)
- scope: pymodaq_data   specialty: hygiene   risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/plotting/utils.py:53`, `packages/pymodaq_data/tests/plotting_utils_test.py`
- finding: packages/pymodaq_data/src/pymodaq_data/plotting/utils.py:PlotColors.check_color|and-should-be-or
- conditions (redraft after veto of the plain `and`->`or`): `pymodaq_gui/__init__.py:99` builds `PlotColors()` at import from the user's config, and a 4-element colour works today (mkPen accepts RGBA); a raise would break `import pymodaq_gui`. So: non-iterables keep raising TypeError (explicit message), an iterable whose length is not 3 logs a warning / `deprecation_msg` and is still accepted; raising is a later release. Tests added only (4-tuple `pytest.warns`, 3-tuple no warning, `test_iterable` unchanged); show the 4-tuple test fails on the old code; pymodaq_gui theming/viewer tests still pass. decider-test-change approved the raising version: it must re-check the `pytest.warns` redraft before the run.
- verdicts: decider-compat-risk: veto as drafted, approve the redraft; decider-test-change: approve for the raising version; round 2 on the warning redraft (2026-12-10): approve (with conditions), recorded verbatim below
- decider-test-change round 2, verbatim: "Verdict: approve (with conditions). No test is deleted, weakened or skipped; the redraft only adds tests; test_iterable stays unchanged. Coverage cannot drop. The pytest.warns test fails on the old code (utils.py:53 `and` makes the guard unreachable for iterables) and passes after. Compat risk handled: non-iterables still raise, wrong-length iterables only warn, so pymodaq_gui/__init__.py:99 keeps importing. Conditions: 1. The warning must be a real Python warning (warnings.warn, or deprecation_msg if it wraps warnings); pytest.warns does not see a plain logger.warning; if a logger is used the test must use caplog; say which in the block. 2. The 3-tuple test must assert no warning, e.g. warnings.simplefilter("error") inside catch_warnings(); a bare construction is not enough. 3. The default PlotColors() (config colours, 3-tuples) must emit no warning; prove it with a test or a run, and check that pytest filterwarnings does not turn warnings into errors for pymodaq_gui. 4. Show the 4-tuple test failing on the old code, and attach before and after coverage numbers for plotting/utils.py. 5. Leave the commented-out loop at utils.py:55-57 alone; un-commenting it would reject non-int values. 6. When a later release makes this raise, test_iterable stays; the 4-tuple test then needs its own change request with a justification and must not be silently edited. Any test removed or loosened, or any coverage drop, turns this into a veto."
- status: done — PR #84 open, awaiting the human: registry risk is medium; plan risk is medium; a decider vetoed or blocked it in the plan; plan shows 1 approving decider(s), 2 needed; reviewer: public_api yes;

## T-pymodaq_data-020 Int extended arrays: no NaN-to-int cast in add_array
- scope: pymodaq_data   specialty: hygiene   risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/h5modules/saving.py:372-373`, `packages/pymodaq_data/tests/h5module_test/saving_test.py` (next to `test_add_array_nan_fill_value`)
- finding: packages/pymodaq_data/src/pymodaq_data/h5modules/data_saving.py:DataExtendedSaver|nan-fill-int-cast
- conditions: fix inside the `np.full` branch of `H5SaverLowLevel.add_array` (module_saving.py:468,492 in pymodaq pass `fill_value=np.nan` explicitly); use 0 only when the dtype is not float/complex and the fill is non-finite, finite explicit fills and float/complex untouched; no signature or default change (saving.py:86, data_saving.py:769 stay); new tests: int array under `warnings.simplefilter('error')` reads back all 0 with int dtype, plus a float case still NaN, both backends and both Qt bindings; no existing test edited (`test_add_array_explicit_fill_value`, NaN tests, `TestDataToExportExtendedSaver::test_save`); show the new test fails on the old code; PR body notes that unfilled int cells equal a real 0 (config_template.toml:30 already says nan is float-only)
- verdicts: decider-compat-risk: approve — conditional on the above; decider-test-change: approve — added test only
- status: done — PR #82 open, awaiting the human: registry risk is medium; plan risk is medium; touches tests: packages/pymodaq_data/tests/h5module_test/saving_test.py

## T-pymodaq_data-021 argmean/argstd with a navigation axis
- scope: pymodaq_data   specialty: refactor   risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/post_treatment/process_to_scalar.py:212-215,239-245`, `packages/pymodaq_data/tests/processeor_test.py:76-84`
- finding: pymodaq_data:argmean-argstd-nav-axis
- conditions: verified in code by triage and both deciders: 1D `values` vs (nav..., N) weights raises AxisError; broadcast `values` to `dat.shape`, `axis=-1`, keep the reduced dim of `w_avg` with `w_avg[..., np.newaxis]` (not `keepdims`, no numpy pin); argmean passes `distribution=` like argmin/argmax (lines 159, 190); no-nav result unchanged (shape (1,)); new test with `nav_indexes=(0,)` for both processors compares each row to `np.average` and checks shape (Nnav,) and nav_indexes; the no-nav test at :76-84 stays as is, only the stale comment at :77 may be reworded (PR body says why); process_to_scalar.py coverage not lower (report before/after); the duplicated argmean/argstd body is not refactored here
- verdicts: decider-compat-risk: approve — conditional; decider-test-change: approve — comment rewording justified by the fix, veto if coverage drops or an assertion is loosened
- status: done — PR #83 open, awaiting the human: registry risk is medium; plan risk is medium; touches tests: packages/pymodaq_data/tests/processeor_test.py
