verdict: changes
public_api: no
behaviour_change: yes
fails_without_fix: yes

## Choices and why

- **Where the change is placed.** Only `H5hspyExporter.export_data` and `build_hyperspy_axis` in
  `h5modules/exporters/hyperspy.py` change, plus a new test file. The plan's `files` line asks for exactly this.
- **Data array = `data.data[0]`.** `DataLoader.load_data` returns a `DataWithAxes`, whose `.data` is a list of
  arrays that already have the right shape. The old `data.data.reshape(..., order='F')` failed with
  `AttributeError: 'list' object has no attribute 'reshape'` (checked by running the new test against dev_agent).
  Only the first array is exported. A node that holds several arrays (multi-channel data) is still not exported in
  full, and no warning says so. The task condition asks for `data.data[0]`; exporting one signal per channel was not
  asked for.
- **Axes come from `Axis` attributes.** The code now uses `ax.label`, `ax.units`, `ax.index` and `ax.get_data()`, and
  an axis counts as navigation when `ax.index in data.nav_indexes`. The old code used dict keys and guessed the index
  from the axis length (`data.shape.index(len(axis))`), which picked the wrong dimension when two dimensions have the
  same size. Using `Axis.index` removes that guess. As a result, the `ValueError` "Signal axis of length ... does
  not match" is no longer raised.
- **Uniformity check written inline.** `build_hyperspy_axis` now uses its own `np.diff` + `np.allclose` check instead
  of `verify_axis_data_uniformity`. This is required: in `h5modules/utils.py` (lines 108-113) both
  `extract_axis` and `verify_axis_data_uniformity` are argument-less `pass` stubs, so calling them with arguments
  raises `TypeError`. The task condition "keep the names in utils.py" is respected: the stubs are untouched and still
  imported (the import is now unused).
- **The array, not the DataWithAxes object, is passed to `Signal1D/2D/BaseSignal`.** This is what the task asks, and
  it fixes the F841 warning (`data_array` was assigned but never used).
- **Test design.** Following the task condition, the test stubs `hyperspy.api_nogui` through `sys.modules` and reloads
  the module. It asserts `H5hspyExporter` exists, which catches the module's blanket `except Exception: pass`. It
  then exports a 1D `DataRaw` and checks the exact array, the file name, and the axis name and type.
- **What a reader could wrongly expect.** Hyperspy is not installed in the dev environment, so the export has never
  been run against the real hyperspy (unverified). Two cases fall back to `BaseSignal` instead of
  `Signal1D/Signal2D`, because `dim = len(axes) - len(nav_axes)` is unchanged: Data1D/Data2D without axes
  (checked: Data2D without axes gives `BaseSignal` with no axes), and Data2D whose signal axes are missing.

## Findings

1. packages/pymodaq_data/src/pymodaq_data/h5modules/exporters/hyperspy.py:116 — `np.allclose(steps, steps[0])` uses the default `atol=1e-8`, which is larger than typical steps of SI-unit axes (seconds, metres). A non-uniform axis is then labelled uniform and exported with the wrong positions. Checked: axis `[0, 1e-12, 3e-12, 10e-12]` gives True. Fix: use a relative tolerance only, e.g. `np.allclose(steps, steps[0], rtol=1e-5, atol=0)` (a uniform `linspace(0, 1e-12, 11)` still passes with `atol=0`, checked). Add a test case with a small-step non-uniform axis that asserts `'_type' == 'DataAxis'`.
2. packages/pymodaq_data/tests/h5module_test/hyperspy_exporter_test.py:39 — `'hspy' in registry or any('hspy' in str(k) ...)`: the second clause is redundant and weakens the assertion. Assert `'hspy' in ExporterFactory.exporters_registry` and that `ExporterFactory.exporters_registry['hspy']['Hyperspy file format']` is `mod.H5hspyExporter`. Minor.
3. packages/pymodaq_data/tests/h5module_test/hyperspy_exporter_test.py:31 — the test leaves global state behind: after `patch.dict` exits, the reloaded module stays in `sys.modules` bound to the stub, the `'hspy'` registry entry stays, and `_Signal.instances` grows. No current test depends on any of this (checked: `exporter_test.py` only asserts that some keys are present). Non-blocking; a fixture that restores the registry entry would be cleaner.

Checks run:
- `merge_gate.py lint`: LINT OK (104 changed lines, product files only, trailers present).
- Branch test copied as `hyperspy_exporter_review_tmp_test.py` and run against dev_agent: 1 failed (`AttributeError` at hyperspy.py:57), so it fails without the fix. The file was removed and `git status` is clean.
- Branch code loaded from /tmp: the branch test passes. Extra case: DataND with a non-uniform nav axis plus a uniform signal axis gives shape (3, 4) and axes `[t DataAxis nav, x UniformDataAxis sig]`, which is correct.
- Drift: none. The diff stays inside the task, and no untouched lines were reformatted.
- Public API: `H5hspyExporter` and the `build_hyperspy_axis` signature are unchanged, and no plugin uses either (grep across packages/).

outside: packages/pymodaq_data/src/pymodaq_data/h5modules/utils.py:extract_axis | extract_axis and verify_axis_data_uniformity are argument-less `pass` stubs kept only as names; now unused by any caller
outside: packages/pymodaq_data/src/pymodaq_data/h5modules/exporters/hyperspy.py:H5hspyExporter.export_data | Data1D/Data2D without axes export as BaseSignal, not Signal1D/2D (dim from axis count), unverified against real hyperspy

summary: Fixes the hyperspy exporter (list data, Axis objects, array passed to Signal*) with a test that fails without the fix; the new uniformity check needs `atol=0` so that small-step SI axes are not wrongly marked uniform.
