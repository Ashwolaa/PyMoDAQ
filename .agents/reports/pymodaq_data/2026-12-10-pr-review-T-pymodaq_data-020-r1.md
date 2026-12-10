verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

## Choices and why
- **Where the fix sits.** It is inside the `np.full` pre-fill branch of `H5SaverLowLevel.add_array` (saving.py:372-377). This is the only place where a scan array is created with a fill value. The other option was to fix the callers instead (`DataExtendedSaver`, or `module_saving.py:468,492` in pymodaq, which pass `fill_value=np.nan` explicitly). The task conditions chose this branch so that every caller is covered and no signature changes. The signatures at saving.py:305, data_saving.py:769 and data_saving.py:1144 are unchanged.
- **The rule.** When the dtype is not `np.inexact` (that is, not float and not complex) and the fill value is non-finite (nan, +inf, -inf), the fill becomes `0`. A finite explicit fill is left as it is, for any dtype. Note that `7.5` on an int dtype still truncates to 7, as before. Float and complex arrays keep NaN/inf.
  - Alternative 1: raise an error. Rejected because callers in pymodaq pass NaN for every dtype on purpose.
  - Alternative 2: use a sentinel such as the dtype's minimum value. Not chosen because the task fixes 0.
  - Before this fix, numpy wrote an undefined value (in practice INT_MIN on int32) and emitted `RuntimeWarning: invalid value encountered in cast`.
- **What a reader could wrongly expect.**
  - An unfilled cell in an integer scan array now holds 0, which cannot be told apart from a real measured 0. The config template already says that nan is only valid for float dtypes (config_template.toml:30).
  - Bool arrays are also "not inexact". A NaN fill used to give `True` and now gives `False`. I checked this with numpy, but no test covers it.
- **Deliberately left out.**
  - No change to the config default (`fill_value = ['nan', '0']`) and no change to `self.fill_value`.
  - No new warning or log message when the fill is replaced.
  - The `enlargeable` (EARRAY) path is not touched: it has no fill.
  - No existing test was edited.
- **Tests.** Two new tests were added next to `test_add_array_nan_fill_value`. Both run on both backends (tables, h5py) through the fixture. Qt bindings do not apply to this pymodaq_data test.
  - An int32 array with a NaN fill, run under `warnings.simplefilter('error')`, reads back with exact dtype int32 and all values 0.
  - A float32 array with a NaN fill reads back as float32 with all values NaN.

## Checks done
- `merge_gate.py lint`: LINT OK, 35 changed lines, product files only, trailers present.
- The branch test file, run against dev_agent code: `test_add_array_nan_fill_int_dtype_is_zero[tables]` and `[h5py]` FAIL with the RuntimeWarning raised as an error. The float test and all existing fill tests pass (8 passed). The temp file was deleted and `git status` is clean.
- The branch code, from an exported copy (with PYTHONPATH pointing to that copy): saving_test.py and data_saving_test.py give 161 passed.
- Scope: the diff only touches saving.py and saving_test.py, with no reformatting of untouched lines. The behaviour change is the intended bug fix agreed in the task conditions, so it is not drift.
- Callers: every `fill_value` passed in `packages/` is numeric (None, np.nan, or the config float), so `np.isfinite` cannot get a non-numeric value from in-repo code.

## Findings
none

outside: packages/pymodaq_data/src/pymodaq_data/h5modules/saving.py:H5SaverLowLevel.add_array|as-is-dynamic-dtype | config `dynamic` default 'as_is' would make `np.dtype(array_type)` raise when array_to_save is None and array_type is None (unverified whether reachable)

summary: Integer (non-float/complex) scan arrays pre-filled in H5SaverLowLevel.add_array now use 0 instead of an invalid NaN-to-int cast (no more RuntimeWarning or garbage values), with a test for each backend that fails on the old code.
