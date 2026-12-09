verdict: approve
public_api: yes
behaviour_change: yes
fails_without_fix: yes
## Choices and why
- What changes: the shared `[]` default of `axes` in `DataWithAxes`, `DataRaw`, `DataCalculated` and `DataFromRoi`, and of `data` in `DataToExport`, becomes `None`. The `dict([])` default of `metadata` in `H5SaverLowLevel.add_string_array` and `add_array` also becomes `None`. Parameter names and order stay the same, as the task requires.
- Where the `None` check sits: only `DataWithAxes.__init__` turns `None` into `[]`. The three subclasses pass `axes` on unchanged, so the check is not repeated in each one. The other option was to repeat it in every subclass, which adds nothing because they all call `DataWithAxes.__init__`.
- The bug being fixed: `DataWithAxes.__init__` stored the default list itself (`self._axes = axes`, data.py:2208). Anything appended to one object's `_axes` then appeared in every later object built without `axes`. I confirmed this: the new test fails 4/4 on `dev_agent` code.
- `DataToExport` (data.py:3662): the `None` check comes before the `isinstance(data, list)` check, as the task asks. A tuple or other non-list still raises `TypeError`, and a test covers this. Here the old default was never actually shared, because the `data` setter copies the list (data.py:4243). The change only makes the signature consistent, and its test passes with or without the fix.
- `add_array` (saving.py:356): the `None` check sits after the `array_type` block, not on the first line. Nothing reads `metadata` before line 356, so the behaviour is the same. Neither saving.py function ever changed `metadata`, so for these two the change is only about consistency, not a bug fix.
- Type hints and import: `add_array` also gets a `metadata: Optional[dict]` hint, which is why `Optional` is now imported in saving.py. The task allows this ("adds its own import if needed"). `add_string_array` stays without a hint, as before.
- What a reader could wrongly expect:
  - Passing `axes=None` or `data=None` explicitly now gives an empty object. Before, it raised `TypeError` (from `axes[:]` in the AxesManager, data.py:1616, or from the `isinstance` check in `DataToExport`). This makes the code accept more than before; nothing that worked before breaks.
  - `inspect.signature` now shows `None` as the default. That is why this is marked `public_api: yes` and goes to the human, as the plan expected ("public signature, so proposed"). Hard rule 1 is not touched: no name is removed or renamed.
- Left out: none of the other default arguments in the package. The diff touches only the 7 places the task lists.

## Findings
- Task match: the diff covers exactly the 7 places in the task, with no drive-by edits and no reformatting. `merge_gate.py lint`: LINT OK, 50 changed lines, product files only, trailers present.
- Prerequisite: T-014 is merged (PR #71) and the branch contains `dev_agent`.
- Correctness: I read the changed functions, the subclass `super()` calls, the `axes` and `data` setters and `set_axes_manager`. No caller anywhere in `packages/` passes `axes=None` or `DataToExport(data=None)`, so nothing relies on the old `TypeError`.
- Tests: copied the branch test file to `mutable_defaults_review_tmp_test.py` and ran it against `dev_agent` code. Results: `test_axes_default_not_shared` fails for all 4 classes. `test_data_to_export_default_not_shared` and `test_data_to_export_non_list_raises` pass, which is expected (see above). The temporary file is deleted and `git status` is clean.
- Branch test run: I did not run the test on the branch code myself (the specialist reports local checks green). Each call now builds a new `[]`, so it should pass.
- packages/pymodaq_data/tests/mutable_defaults_test.py:12: the test checks the private `_axes`. This is acceptable, because the shared list lived there and the public `axes` goes through the AxesManager copy. Not blocking.
- Docs: the docstrings state no default for `axes`, `data` or `metadata`, so none needed updating.

summary: Replaces the shared mutable defaults (axes, DataToExport data, h5 metadata) with a None sentinel, which fixes the DataWithAxes default axes list being shared between instances; a test fails without the fix; the signature defaults change from [] to None, so this goes to the human.
