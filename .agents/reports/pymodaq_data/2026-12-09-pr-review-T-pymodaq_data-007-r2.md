verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

## Choices and why

- **Where the change is placed.** Only `H5hspyExporter.export_data` and `build_hyperspy_axis` in
  `h5modules/exporters/hyperspy.py` change, and one test file is added. The plan's `files` line asks for exactly this.
- **Data array = `data.data[0]`.** `DataLoader.load_data` returns a `DataWithAxes`, whose `.data` is a list of arrays
  that already have the right shape. The old `data.data.reshape(...)` could not work on a list. Only the first array
  is exported: a node with several arrays (multi-channel data) is still only partly exported, and no warning says so.
  The task condition asks for `data.data[0]`; exporting one signal per channel was not asked for.
- **Axes come from `Axis` attributes.** The code uses `ax.label`, `ax.units`, `ax.index` and `ax.get_data()`. An axis
  is a navigation axis when `ax.index in data.nav_indexes`. The old code read dict keys and guessed the index from the
  axis length, which picked the wrong dimension when two dimensions have the same size. As a result, the old
  `ValueError` "Signal axis of length ... does not match" can no longer be raised.
- **Uniformity check written inline.** `np.diff` + `np.allclose(steps, steps[0], rtol=1e-5, atol=0)` replaces
  `verify_axis_data_uniformity`. That helper and `extract_axis` in `h5modules/utils.py` are argument-less `pass` stubs,
  so calling them with an argument raises `TypeError` (seen in the dev_agent run below). The task condition keeps
  their names: the stubs are untouched and still imported, though the import is now unused. `atol=0` (added in
  rework r1) makes the check purely relative. With the default `atol=1e-8`, an axis with SI-scale steps
  (seconds, metres) such as `[0, 1e-12, 3e-12, 10e-12]` was wrongly labelled uniform. `rtol=1e-5` still accepts float
  rounding in `linspace`/`arange` axes (the test checks `arange(5)*1e-12`). An axis with a single point gets a
  `DataAxis`, because no step can be computed.
- **The array, not the DataWithAxes object, is passed to `Signal1D/2D/BaseSignal`.** The task asks for this, and it
  also fixes the F841 warning (unused `data_array`).
- **Test design.** As the task asks, the test stubs `hyperspy.api_nogui` through `sys.modules`, reloads the module and
  checks that `H5hspyExporter` exists and is the registry entry `['hspy']['Hyperspy file format']`. This catches the
  module's blanket `except Exception: pass`. It then exports a 1D `DataRaw` and asserts the exact array, the file
  name, and the axis name and type. A second test covers the small-step uniform and non-uniform axes.
- **What a reader could wrongly expect.** Hyperspy is not installed in the dev environment, so the export has never
  run against the real hyperspy (unverified). `dim = len(axes) - len(nav_axes)` is unchanged, so Data1D/Data2D
  without axis data still fall back to `BaseSignal` instead of `Signal1D/Signal2D`. A stale
  "TODO ... done by Nicolas" comment inside the rewritten block was removed.

## Previous review (r1)

1. hyperspy.py `np.allclose` default atol: **fixed** (`atol=0`, `rtol=1e-5`). A test with a non-uniform small-step axis
   asserts `'_type' == 'DataAxis'`.
2. Weak registry assertion: **fixed**. It now asserts the exact registry entry `is mod.H5hspyExporter`.
3. Global state left by the test (reloaded module, registry entry, `_Signal.instances`): still present. r1 rated it
   non-blocking, and it stays non-blocking here: no other test depends on it (`exporter_test.py` passes in the same
   session, see below).

## Findings

None blocking.

Checks run:
- `merge_gate.py lint`: LINT OK (115 changed lines, product files only, trailers present).
- Branch test copied as `hyperspy_exporter_review_tmp_test.py` and run against dev_agent code: both tests fail
  (`TypeError` from the `verify_axis_data_uniformity` stub at hyperspy.py:118). The file was removed and
  `git status` is clean.
- Branch code (git archive into a temp dir, through PYTHONPATH; checked that `exporter.__file__` came from it):
  `hyperspy_exporter_test.py` + `exporter_test.py` give 8 passed.
- Drift: none. Every hunk is inside the task's lines, and no untouched lines were reformatted.
- Public API: `H5hspyExporter` and the `build_hyperspy_axis` signature are unchanged.

outside: packages/pymodaq_data/src/pymodaq_data/h5modules/utils.py:extract_axis | extract_axis and verify_axis_data_uniformity are argument-less `pass` stubs, now imported but unused by any caller
outside: packages/pymodaq_data/src/pymodaq_data/h5modules/exporters/hyperspy.py:H5hspyExporter.export_data | multi-channel nodes export only data.data[0] with no warning; Data1D/2D without axes export as BaseSignal (unverified against real hyperspy)

summary: Fixes the hyperspy exporter (list data, Axis objects, array passed to Signal*, relative-only uniformity check) with tests that fail without the fix.
