verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

## Choices and why
- Placement: both changes stay inside the two empty tests named by the task (`TestH5SaverLowLevel::test_add_string_array` and `::test_incremental_group` in `packages/pymodaq_data/tests/h5module_test/saving_test.py`). The only other change is removing the `#todo` / `# "todo` placeholder comments. No helper, fixture or product file was touched.
- Both backends: the tests use the existing `h5saver_lowlevel` fixture (conftest.py:12). It is parametrized over `tables` and `h5py`, so the task's "both backends" condition holds without adding `parametrize`. Verified: 4 cases pass (tables and h5py for each test).
- What `test_add_string_array` checks: it reads the attributes that `add_string_array` sets (saving.py:293-300). These are `shape == (0,)`, `data_type == 'strings'`, the metadata key and `TITLE`, plus the node path. It then appends two strings and checks that `read()` returns exactly `['a', 'bc']`. One leftover assert, `get_node(...) is not None`, is weak, but the exact path assert above it makes it redundant. It is not the only check, so it does not break the task's "not `is not None`" condition.
- What `test_incremental_group` checks:
  - The first group's name and attributes: `/RawData/Detector000`, `type`, `settings`, metadata and `TITLE`.
  - The counter goes up when called with the `GroupType` enum (`Detector001`). This exercises the `enum.Enum -> .name` branch at saving.py:474.
  - Each type has its own counter (`Scan000`).
  - A nested `ch` group gets an empty `type` (the `else` branch at saving.py:487-488).
  - `get_last_group` returns the second detector. This comparison works on both backends through `Node.__eq__` (backends.py:191).
  Together these cover saving.py lines ~468-491, the "lines ~480-499 now hit" condition. Coverage cannot drop because no test was removed; I did not measure the exact percentage.
- Deliberately left out: the test does not check how the increment behaves after more than 999 groups, or when a group name of one type contains another type's name. Both are existing behaviour (substring matching at saving.py:479) that the task did not ask to test.
- A reader could wrongly expect this to be a bug fix. It only adds asserts to the existing behaviour and changes no product code.

## Findings
None. merge_gate lint: `LINT OK`, 43 changed lines, product files only, trailers present.
Checks done:
- I ran the branch test file against dev_agent code as a temporary copy (`saving_review_tmp_test.py`): 4/4 passed. Then I deleted it, and `git status` is clean.
- fails_without_fix is n/a because this is a test-quality task with no product fix.

outside: packages/pymodaq_data/src/pymodaq_data/h5modules/saving.py:H5SaverLowLevel.add_incremental_group|substring type match | increment search uses `capitalize(type) in node` (substring), so a type whose name is contained in another's group names could share counters (unverified whether any GroupType pair collides)

summary: Replaces the two empty H5SaverLowLevel tests with exact asserts on node paths, increments, types and attributes of `add_string_array` and `add_incremental_group`, on both h5 backends; test-only, no behaviour change.
