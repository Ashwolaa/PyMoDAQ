verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a
## Choices and why
- Placement: the parametrized `test_axis_index` now branches on `index`, so each of the 4 ids runs its own case: -1 raises ValueError, 0 and 1 check that the axis length equals `DATA2D.shape[index]`, 3 raises IndexError. Four separate functions, or a parametrize over `(index, expected)` tuples, would also have worked. The if/elif keeps the test ids the finding names (`[-1]`, `[0]`, `[1]`, `[3]`), so test history stays comparable.
- The axis-index-2 IndexError case used to run the same way under all 4 ids. It now lives in its own test, `test_axis_index_out_of_dimension`, and runs once. The task asks to keep it, and its body is unchanged.
- Index 3 now really runs and asserts `IndexError`, raised by the explicit check in `DataUniform.get_shape_from_index` (data.py:1869-1870). Index 2 also raises IndexError, but from tuple indexing (`_data_shape[2]`), so the two cases cover different lines.
- Rework after review r1: the old index-0 case built a 10-point axis for a 5-row dimension. That mismatch was the only test of the axis resize path (`DataUniform._check_axis`, data.py:1883-1889). It is now its own test, `test_axis_size_mismatch_is_resized`. The test checks that `data_mod.DataSizeWarning` is emitted (`pytest.warns`, class at data.py:129) and that the resized axis has length `DATA2D.shape[0]`. A reader could take the old 10-point axis for a typo. It was deliberate coverage, and the new test name now says so.
- Left out: no `match=` on the `pytest.raises` calls. This keeps the same strictness as before; adding one is optional.

## Review r1 findings
1. data.py coverage drop (data.py:665, 1884-1889): fixed. The data.py coverage report for data_test.py is identical on dev_agent and on the branch: same 573 missed lines, and `coverage report -m` output matches line for line.

## Findings
None.

Checks done:
- `merge_gate.py lint` OK: 22 changed lines, product files only, trailers present.
- The diff only touches `packages/pymodaq_data/tests/data_test.py:702-721`. No product code changes, no test is deleted, and each original assertion is still there, now run once per relevant id.
- I ran the branch test file as `data_review_tmp_test.py` against dev_agent code: 230 passed. The 6 `axis_index`/`size_mismatch` tests pass, as expected for a test-only change. The temporary file was removed and `git status` is clean.

outside: packages/pymodaq_data/src/pymodaq_data/data.py:DataUniform.get_shape_from_index | index == ndim passes the `index > len(...)` guard and raises a bare tuple IndexError instead of the explicit message (off-by-one, `>=` intended; unverified intent)

summary: Splits test_axis_index so each parameter runs its own case, really asserts the index-3 IndexError, and moves the axis-size-mismatch resize check into its own test, with data.py coverage unchanged.
