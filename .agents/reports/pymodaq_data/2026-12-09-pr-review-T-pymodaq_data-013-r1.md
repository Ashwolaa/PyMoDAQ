verdict: changes
public_api: no
behaviour_change: no
fails_without_fix: n/a
## Choices and why
- Placement: the parametrized `test_axis_index` now branches on `index` so each of the 4 ids runs its own case (-1 -> ValueError, 0/1 -> axis length equals `DATA2D.shape[index]`, 3 -> IndexError). Alternative: four separate test functions or a parametrize over `(index, expected)` tuples; the if/elif keeps the existing test ids (`[-1]`, `[0]`, `[1]`, `[3]`) that the finding names, so history stays comparable.
- The axis-index-2 IndexError case, which the old body ran identically under all 4 ids, moved to a new non-parametrized `test_axis_index_out_of_dimension`. It runs once instead of four times; the task condition asks to keep it, and it is kept unchanged.
- Index 3 now really runs and asserts `IndexError` (from `DataUniform.get_shape_from_index`, data.py:1870, called by `_check_axis`). Index 2 raises IndexError too, but from tuple indexing (`_data_shape[2]`), not from the explicit raise: the two cases hit different lines, so keeping both is not redundant.
- Left out: the old index-0 case built a 10-point axis for a 5-row dimension, which exercised the DataSizeWarning resize path (`DataUniform._check_axis`, data.py:1883-1889) and the `Axis.scaling` setter (data.py:665). The new case uses a correctly sized axis, so that path is no longer exercised (see finding 1). A reader could wrongly think the old index-0 case was just a typo; it was the only test of the resize path in data_test.py (no test in packages/*/tests references DataSizeWarning).
- No `match=` on the `pytest.raises` calls: same strictness as before; adding one is optional.

## Findings
1. packages/pymodaq_data/tests/data_test.py:708 — task condition "data.py coverage does not drop" is broken: measured with pytest-cov on data_test.py, dev_agent misses 573 lines of data.py, the branch misses 579 (newly uncovered: data.py:665 and data.py:1884-1889, the axis-size mismatch warning and resize). Fix: keep a mismatched-size case, e.g. in the `index == 0` branch or its own test: `with pytest.warns(data_mod.DataSizeWarning): data = init_data(DATA2D, 2, axes=[init_axis(np.zeros((10,)), 0)])` then `assert len(data.get_axis_from_index(0)[0]) == DATA2D.shape[0]` (check the warning class is importable from `data_mod`; unverified).

Checks done: `merge_gate.py lint` OK (19 changed lines, product files only, trailers present). Test-only change, no product code, no public name touched. Branch test file run against dev_agent code: 229 passed (the 5 `test_axis_index*` cases pass). Temporary file removed, `git status` clean.

outside: packages/pymodaq_data/src/pymodaq_data/data.py:DataUniform.get_shape_from_index | index == ndim passes the `index > len(...)` guard and raises a bare tuple IndexError instead of the explicit message (off-by-one, `>=` intended; unverified intent)

summary: Splits test_axis_index so each parameter runs its own case and the index-3 IndexError is actually asserted, but drops the only test of the axis-size-mismatch resize path (data.py:1884-1889), which the task required to keep covered.
