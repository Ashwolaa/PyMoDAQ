verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

## Choices and why

- **Where the change is placed.** Only `H5hspyExporter.export_data` and `build_hyperspy_axis` in
  `h5modules/exporters/hyperspy.py` change, and one test file is added. The plan's `files` line asks for exactly this.
- **Data array = `data.data[0]`.** `DataLoader.load_data` returns a `DataWithAxes`, whose `.data` is a list of arrays
  that already have the right shape. The old `data.data.reshape(...)` could not work on a list. Only the first array
  is exported, so a node with several arrays (multi-channel data) is still only partly exported, and no warning says so.
  The task condition asks for `data.data[0]`. Exporting one signal per channel was not asked for.
- **Axes come from `Axis` attributes.** The code uses `ax.label`, `ax.units`, `ax.index` and `ax.get_data()`. An axis
  is a navigation axis when `ax.index in data.nav_indexes`. The old code read dict keys and guessed the index from the
  axis length, which picked the wrong dimension when two dimensions have the same size. Because of this, the old
  `ValueError` "Signal axis of length ... does not match" can no longer be raised.
- **Uniformity check written inline.** `np.diff` + `np.allclose(steps, steps[0], rtol=1e-5, atol=0)` replaces
  `verify_axis_data_uniformity`. That helper and `extract_axis` in `h5modules/utils.py` are argument-less `pass` stubs,
  so calling them with an argument raises `TypeError` (seen in the dev_agent run below). The task condition keeps
  their names, so the stubs are untouched and still imported, though the import is now unused. `atol=0` makes the
  check purely relative. With the default `atol=1e-8`, an axis with SI-scale steps (seconds, metres) such as
  `[0, 1e-12, 3e-12, 10e-12]` was wrongly labelled uniform. `rtol=1e-5` still accepts float rounding in
  `linspace`/`arange` axes (the test checks `arange(5)*1e-12`). An axis with a single point gets a `DataAxis`,
  because no step can be computed.
- **The array, not the DataWithAxes object, is passed to `Signal1D/2D/BaseSignal`.** The task asks for this, and it
  also fixes the F841 warning (unused `data_array`).
- **Test design.** As the task asks, the test stubs `hyperspy.api_nogui` through `sys.modules`, reloads the module and
  checks that `H5hspyExporter` exists and is the registry entry `['hspy']['Hyperspy file format']`. This catches the
  module's blanket `except Exception: pass`. It then exports a 1D `DataRaw` and asserts the exact array, the file
  name, and the axis name and type. A second test covers a uniform and a non-uniform axis with small steps.
- **What a reader could wrongly expect.** Hyperspy is not installed in the dev environment, so the export has never
  run against the real hyperspy (unverified). `dim = len(axes) - len(nav_axes)` is unchanged, so Data1D/Data2D
  without axis data still fall back to `BaseSignal` instead of `Signal1D/Signal2D`. A stale
  "TODO ... done by Nicolas" comment inside the rewritten block was removed.

## Previous review (r2)

r2 approved with no blocking findings. The branch still has the same two commits and the same diff
(`5ac8659e0`, `90d1762f4`; 89 insertions, 26 deletions in 2 files). The rebase did not touch these files.
The r1 global-state remark (reloaded module, registry entry, `_Signal.instances`) is still non-blocking:
`exporter_test.py` passes in the same session.

## Findings

None.

Checks run (r3):
- `merge_gate.py lint --branch agent/pymodaq_data/refactor/2026-12-09 --task-id T-pymodaq_data-007`: LINT OK
  (115 changed lines, product files only, trailers present).
- The branch test was copied as `hyperspy_exporter_review_tmp_test.py` and run against dev_agent code. Both tests fail
  with `TypeError: verify_axis_data_uniformity() takes 0 positional arguments but 1 was given` (hyperspy.py:118).
  The file was removed and `git status` is clean.
- The branch code was extracted with git archive into a temp dir and used through PYTHONPATH. `exporter.__file__`
  resolved to the temp dir. `hyperspy_exporter_test.py` + `exporter_test.py`: 8 passed.
- Callers: grep over `packages/` finds no other user of `build_hyperspy_axis`, `H5hspyExporter`, `extract_axis` or
  `verify_axis_data_uniformity` outside hyperspy.py and utils.py.
- Drift: none. Every hunk is inside the task's lines and no untouched lines were reformatted. Public names and
  signatures are unchanged.

outside: packages/pymodaq_data/src/pymodaq_data/h5modules/utils.py:extract_axis | extract_axis and verify_axis_data_uniformity are argument-less `pass` stubs, now imported but unused by any caller
outside: packages/pymodaq_data/src/pymodaq_data/h5modules/exporters/hyperspy.py:H5hspyExporter.export_data | multi-channel nodes export only data.data[0] with no warning; Data1D/2D without axes export as BaseSignal (unverified against real hyperspy)

summary: Fixes the hyperspy exporter (list data, Axis objects, array passed to Signal*, relative-only uniformity check) with tests that fail without the fix.
