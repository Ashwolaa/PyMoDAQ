verdict: approve
public_api: yes
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq_data-019 r2
Branch `agent/pymodaq_data/hygiene/2026-12-10-plotcolors-check-color` (commits 9255ea154, fd7bc4404, rebased on dev_agent), run 2026-12-10-merge-T-pymodaq_data-019-r2.

## Choices and why
- **Where the fix goes.** The change is in `PlotColors.check_color` (`pymodaq_data/plotting/utils.py`), the only place a single colour is checked. `check_colors` and `__init__` are unchanged. This is the file the task block's `files:` line names.
- **Warn, don't raise.** A colour of the wrong length gets a warning and is still accepted. The alternative was to raise (the original `and` -> `or` draft), but decider-compat-risk vetoed it. `pymodaq_gui/__init__.py:99` builds `PlotColors()` at import time from the user's config, and 4-element (RGBA) colours work today, so raising would break `import pymodaq_gui` for those users. Raising is left for a later release.
- **Which warning.** The code uses `warnings.warn(..., UserWarning)`, not `logger.warning` and not `deprecation_msg`. decider-test-change's condition 1 asks for a real Python warning that `pytest.warns` can see. A DeprecationWarning is hidden by default and is ignored by the repo's pytest `filterwarnings`, so users would never see it. A UserWarning is shown.
- **Only Sized colours are length-checked.** The rework uses `isinstance(color, Sized) and len(color) != 3`, so the check never iterates the colour. Calling `tuple(color)` (r1) used up one-shot iterators: `PlotColors([(x for x in (1, 2, 3))])[0]` returned `()`. Now it returns `(1, 2, 3)`, as on dev_agent (checked by running the branch code), and the new test `test_generator_color_not_consumed` covers it. The cost: an iterator colour of the wrong length gets no warning. This is deliberate, since checking it would mean consuming it.
- **Non-iterables.** These still raise TypeError. The message is now the explicit "Colors should be a list of 3-tuple..." text. Before, the TypeError came from `len()` ("object of type 'int' has no len()"), so the exception type is unchanged and only its text differs.
- **`stacklevel=2`.** The warning points at the `self.check_color(color)` line in `check_colors` (utils.py:51, checked by running it), not at the user's call. `stacklevel=4` would name the caller of `PlotColors(...)`. This is cosmetic and was left as is.
- **Left out on purpose.** The commented-out per-value loop stays commented (decider-test-change condition 5): enabling it would reject the float colours that `matplotlib_plotters.py:25` passes.
- **What a reader could wrongly expect.** No values are checked: strings are Iterable and Sized, so `"red"` passes silently and `"blue"` only warns, as before apart from the warning. The theme code (`plot_theme.py:55-57`) writes a 3-element foreground into `colors[0]`, so `import pymodaq_gui` does not warn with the default config.

## Previous report (r1) findings
- utils.py:56, one-shot iterator consumed: FIXED (Sized check, plus a regression test).
- utils.py:59, `tuple(color)` built twice: FIXED (no tuple is built any more; `len(color)` is called twice on a Sized object, which costs nothing).
- Optional `stacklevel=4`: not taken. Not blocking, and explained above.

## Findings
None blocking.

outside: packages/pymodaq_data/src/pymodaq_data/plotting/utils.py:PlotColors.__init__|outer-generator-consumed | `PlotColors(<generator of colours>)` is iterated by check_colors and then again in __init__, so it ends up empty (read in code, not run; pre-existing, unverified at runtime)

## Checks done
- `merge_gate.py lint`: LINT OK (29 changed lines, product files only, trailers present). `git diff --check` is clean. Only the 2 task files are touched, with no reformatting of untouched lines.
- The behaviour change (a new UserWarning from a public static method) is what the task asks for, so it is not drift. It still counts as public_api/behaviour_change for the human gate.
- fails_without_fix: ran the branch's test file as `plotting_utils_review_tmp_test.py` against dev_agent code: `test_wrong_length_color_warns` FAILS (DID NOT WARN), 7 pass. File deleted, `git status` clean.
- Branch code run in isolation: generator colour kept as (1, 2, 3); 4-tuple warns with the message "length 4"; 3-element int and float colours give no warning under `simplefilter("error")`; `5` and `None` raise TypeError.
- The tests assert exact values (stored colour, warning match, no warning under error filter, generator result). `test_iterable` is unchanged (condition 6).
- Callers: every `PlotColors()` caller in `packages/` (gui viewers, roi, lineout, daq_scan, matplotlib plotters) passes the config default or 3-element lists. No caller is affected.
- Unverified: the full pymodaq_data and pymodaq_gui suites on branch code under pyqt6/pyside6 (no checkout allowed). The default `PlotColors()` no-warning path was verified only through the branch test running in the package (it passes on dev_agent, and the code path does not change for 3-tuples).

summary: PlotColors.check_color now raises an explicit TypeError for non-iterable colours and emits a UserWarning, while still accepting the colour, for a sized colour that does not have 3 elements; one-shot iterator colours are no longer consumed.
