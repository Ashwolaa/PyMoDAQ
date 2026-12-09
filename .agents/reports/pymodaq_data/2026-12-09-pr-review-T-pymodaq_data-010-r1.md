verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a
## Choices and why
- Placement: only `packages/pymodaq_data/tests/h5module_test/data_saving_test.py` changes, in the two `test_save` tests the task names (`TestDataToExportSaver`, `TestDataToExportExtendedSaver`). No product code is touched, so "fails without fix" does not apply: this is a test-quality task, not a bug fix.
- `TestDataToExportSaver::test_save` now also asks for the `init_data_to_export` fixture. It is the same fixture instance that `create_h5_with_data_to_export` writes (pytest caches a fixture once per test), so the expected errors and axes come from the objects that were actually saved. The other option was to rebuild the expected values by hand, but the errors are random (`np.random.random_sample`), so they could not be written as literals.
- What is asserted: the exact number of nodes under `/RawData/MyDet` (23 in the plain saver; 29 in the extended saver, which adds a `NavAxes` group and 2 nav axes), the exact sorted list of the 15 data/axis/error paths (plain test), the `shape` attribute of each node, and the stored values. Integer data is compared with `np.array_equal` and float data/errors/axes with `np.allclose`. That is a choice of tolerance, not looser checking.
- Extended test: as the task asks, it keeps `add_data(det_group, data_to_export, INDEXES)` and uses `EXT_SHAPE=(5, 10)` with two nav axes. It checks that every data/error array has shape `EXT_SHAPE + data shape`, and that the slot at `INDEXES=[4,3]` holds the saved data and errors. 0D data is expected to have shape `EXT_SHAPE + ()` (the `(1,)` is squeezed), which is what the saver does today. Both backends pass.
- The task condition "no assert only inside a walk_nodes loop" is met. The shape loop is guarded by `n_checked == 12`, so an empty loop cannot pass silently, and every value check uses `get_node` on explicit paths.
- Left out: unwritten positions (NaN or garbage fill) and node attributes other than `shape`/`data_type` are not checked; `test_fill_value_nan_unwritten_positions` already tests the fill. Paths in the extended test are covered by count and shape checks, not by an explicit list (the plain test has the list).
- Do not read the new asserts as a spec for the HDF5 layout. They pin the layout the saver produces now (CHxx/DataXX/ErrorBarXX/AxisXX names, 0D squeezed in the extended case). A deliberate layout change will have to update them.

## Findings
none. Checks I ran: `merge_gate.py lint` OK (88 changed lines, product files only, trailers present). I ran the branch's test file, copied as `data_saving_review_tmp_test.py`, against dev_agent code: 137 passed, the 4 target cases ([tables|h5py] x 2) included. I then deleted the copy and `git status` is clean. The diff does not reformat or touch any other line.

outside: packages/pymodaq_data/src/pymodaq_data/h5modules/data_saving.py:DataExtendedSaver|nan-fill-int-cast | default NaN fill of an extended int array raises "RuntimeWarning: invalid value encountered in cast" (also on dev_agent, seen in TestDataToExportExtendedSaver::test_save)

summary: The two assertion-free `test_save` smoke tests now check the node count, the paths, the shapes and the stored values (data, errors, axes, nav axes, the extended slot at INDEXES) on both backends, with no product change.
