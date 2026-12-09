verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

## Choices and why

- Placement: the change touches only `packages/pymodaq_data/tests/plotting_utils_test.py`, the three tests the task names (`test_get_item`, `test_len`, `test_iter`). No product code changes. `test_iterable` is left as it was.
- "Valid colour" is checked as "a 3-tuple" (`isinstance(color, tuple)`, `len(color) == 3`), not as "three ints in 0-255". `PlotColors.__getitem__` always returns `tuple(...)`. The 0-255 range check is commented out in `check_color`, and the default colours come from the user-editable config (`data.plotting.plot_colors`). A range assert would test the user's config, not the class. A stricter test was possible, but it would fail on any odd config.
- Same index gives the same colour, and the wrap-around (`pcolor[item + len(pcolor)] == color`) is asserted. This pins the `item % len` behaviour of `__getitem__`, so the test now catches a lost modulo.
- Randomness: `test_get_item` uses a local `random.Random(1234)` and `test_len` uses `random.Random(1234).randrange(10) + 1`. The global `random` seed is never touched, as the task condition asks. In `test_len` this makes N one fixed value, so the test no longer varies N between runs. It could have looped over a range of N; it does not (choice of the specialist, unverified why).
- `test_iter` asserts that the `np.array` shape is `(len, 3)`, that iterating gives `len` items, that iteration matches indexing, and that the array rows match the iterated colours. Iterating twice over the same object also exercises the `__iter__` counter reset.
- Not done: nothing changes `check_color`'s faulty condition (see the outside line). That is product code and out of scope for a test-quality task.

## Findings

None. Checks done:
- Task match: all of the task conditions are met. `plotting/utils.py` was read, behaviour is asserted, a local seeded Random is used, and coverage of `plotting/utils.py` is 87% before and after (measured with `coverage run` on dev_agent code).
- Drift: none. 13 lines added and 3 removed, all inside the three target tests. No test was deleted. Every old line was either kept or replaced by a stronger version: the old `np.array(pcolor)` line is kept, now with its shape asserted.
- `merge_gate.py lint`: LINT OK (16 changed lines, product files only, trailers present).
- I ran the branch test file as `plotting_utils_review_tmp_test.py` against dev_agent code: 4 passed. The temp file was deleted and `git status` is clean.
- Public API, behaviour: unchanged (test-only diff).
- Not run: the PyQt6/PySide6 matrix. This module has no Qt, so it does not apply.

outside: packages/pymodaq_data/src/pymodaq_data/plotting/utils.py:PlotColors.check_color|and-should-be-or | `not isinstance(color, Iterable) and len(color) != 3` never rejects a wrong-length iterable (should be `or`)

summary: Adds real assertions to the three TestPlotColor tests (3-tuple colours, stable indexing with wrap-around, array shape, iteration matches len and indexing) and replaces the global random with a seeded local `random.Random`; test-only, coverage unchanged at 87%.
