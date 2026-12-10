verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: yes

# PR review T-pymodaq_data-018 r1 (run 2026-12-10-merge-T-pymodaq_data-018-r1)

Branch: agent/pymodaq_data/hygiene/2026-12-10-get-shape-from (1 commit, 0bdcdf2b3), 11 changed lines.

## Choices and why
- Where: only the bounds checks inside `AxesManagerUniform.get_shape_from_index` (data.py:1869) and
  `AxesManagerSpread.get_shape_from_index` (data.py:2045) change, from `index > len(self._data_shape)` to `>=`.
  The alternative was to fix the check once in a shared base-class helper; the task block allows only the two
  comparisons, and both methods are separate implementations of an abstract method, so each is fixed in place.
- Effect: for `index == ndim` the method used to fall through to `self._data_shape[index]` and raise the generic
  `IndexError('tuple index out of range')`. It now raises the method's own
  `IndexError('The specified index does not correspond to any data dimension')`. The exception type is the same, so
  callers that catch `IndexError` see no difference; only the message text changes (decider-compat-risk: approve on
  that basis). Valid indexes `0..ndim-1` and negative indexes behave as before.
- Tests: one `pytest.raises(IndexError, match='does not correspond')` with `len(DATA2D.shape)` was appended to the
  existing uniform test, and a new spread test uses the `init_data_spread` fixture with `len(data_array.shape)`.
  The `match=` is what makes the tests fail on the old code: a bare `pytest.raises(IndexError)` would already pass
  there, which is why the existing `get_shape_from_index(2)` assertion never caught the bug. The existing `-1` and `2`
  assertions are untouched, as the task asked.
- Left out on purpose: `AxesManagerBase._has_get_axis_from_index` (data.py:1674) has the same `>` check. It is
  outside the files the task names, so it is filed as an outside finding below instead of being fixed here.
- What a reader could wrongly expect: this is not a crash fix. Before the change, `index == ndim` already raised
  `IndexError`. Only the message is now the method's own, which callers can recognise.

## Checks done
1. Task match and drift: the diff is exactly the two comparisons plus the tests the task block lists. There is no
   reformatting and no other edit. `merge_gate.py lint`: `LINT OK, 11 changed lines, product files only, trailers present`.
2. Correctness: the callers I read are `_check_axis` (data.py:1883,1886), `get_axis_from_index` uniform (1919) and
   spread (2076). Each passes an axis index. Before the change, `index == ndim` already raised `IndexError` there,
   so these callers meet no new exception type. The only other caller in `packages/` is data_test.py:745 (valid index).
3. Behaviour and API: the name, signature, return value and exception type are unchanged. Only the message differs
   for `index == ndim`.
4. Tests: I ran the branch's data_test.py, copied as `data_review_tmp_test.py`, against the dev_agent code
   (`-k get_shape_from_index`, py3.14 env). Both new assertions FAIL with
   `Actual message: 'tuple index out of range'`
   (TestDataWithAxesUniform::test_get_shape_from_index, TestDataWithAxesSpread::test_get_shape_from_index_out_of_range).
   I removed the file afterwards and `git status` is clean. I did not run the tests on the branch code myself
   (worktree stays on dev_agent), but the `>=` makes both raise the matched message (unverified by execution; CI
   runs them on the PR). Coverage cannot drop because only tests were added; I did not measure it.
5. Docs: the docstrings ("Get the data shape at the given index") are unchanged and still accurate.

## Findings
none

outside: packages/pymodaq_data/src/pymodaq_data/data.py:AxesManagerBase._has_get_axis_from_index|gt-should-be-ge | same `index > len(self._data_shape)` off-by-one at data.py:1674: index == ndim is not rejected (harmless today, returns False, None; unverified whether any caller relies on it)

summary: get_shape_from_index on uniform and spread axes managers now rejects index == ndim with its own documented IndexError message instead of a generic tuple IndexError, with tests that fail on the old code.
