verdict: changes
public_api: yes
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq_data-019 r1
Branch `agent/pymodaq_data/hygiene/2026-12-10-plotcolors-check-color` (commit f1c614c66), merge run 2026-12-10-merge-T-pymodaq_data-019-r1.

## Choices and why
- **Where the fix goes.** The fix is in `PlotColors.check_color` (`plotting/utils.py`), the only place that checks a colour. `check_colors` and `__init__` are unchanged. This follows the task block's `files:` line.
- **Warn, don't raise.** A colour that is iterable but does not have 3 elements now gets a warning and is still accepted. Raising was the other option (the original `and`->`or` draft), but decider-compat-risk vetoed it. `pymodaq_gui/__init__.py:99` builds `PlotColors()` at import time from the user's config, and RGBA (4-element) colours work today, so raising would break `import pymodaq_gui` for those users. Raising is left for a later release.
- **Which warning.** The code calls `warnings.warn(..., UserWarning)`. It does not use `logger.warning` or `deprecation_msg`. decider-test-change's condition 1 asks for a real Python warning so that `pytest.warns` can see it. `deprecation_msg` would emit a DeprecationWarning, which Python hides by default, and the root `pyproject.toml` `filterwarnings` ignores DeprecationWarning, so users would never see it. A UserWarning is shown, and it is not turned into an error (`filterwarnings` only ignores Deprecation/PendingDeprecation warnings).
- **`stacklevel=2`.** The warning is reported at the `self.check_color(color)` line inside `check_colors` (utils.py:50, checked by running it), not at the user's code. `stacklevel=4` would point at the caller of `PlotColors(...)`. This is cosmetic, not a blocker.
- **Non-iterables.** These still raise TypeError with the same message as before. The old guard `not isinstance(...) and len(...)` already raised TypeError for them, because `len()` of a non-iterable raises TypeError. The new code only makes the raise explicit.
- **Left out on purpose.** The commented-out per-value loop (utils.py:60-62) stays commented (decider-test-change condition 5): enabling it would reject non-int values, such as the floats `matplotlib_plotters.py:25` passes.
- **What a reader could wrongly expect.** Strings are Iterable, so `"red"` passes silently and `"blue"` only warns. Same acceptance as before.

## Findings
- packages/pymodaq_data/src/pymodaq_data/plotting/utils.py:56 — `len(tuple(color))` uses up a one-shot iterator: `PlotColors([(x for x in (1, 2, 3))])[0]` now returns `()`. The old code returned `(1, 2, 3)` (checked by running both versions). A silent behaviour change, so out of scope for hygiene. Fix: only check the length of `Sized` colours (`isinstance(color, collections.abc.Sized) and len(color) != 3`) or never iterate `color` in the check. Optionally add a test for it. No current caller in `packages/` passes an iterator; all pass lists, tuples or config lists (checked by grep).
- packages/pymodaq_data/src/pymodaq_data/plotting/utils.py:59 — `tuple(color)` is built twice (once for the check, once in the message). Store the length once. Do this together with the fix above.
- Optional, not blocking: utils.py:59 `stacklevel=2` points inside the library (see Choices). `stacklevel=4` would name the user's call site.

## Checks done
- Task match: the diff is limited to the two files in the task block, with no reformatting of untouched lines. `merge_gate.py lint`: LINT OK (23 changed lines, product files only, trailers present). `git diff --check` is clean.
- The behaviour change (a new UserWarning from a public static method) is what the task block asks for, so it is not drift. It still counts as public_api/behaviour_change for the human gate.
- fails_without_fix: ran the branch's `plotting_utils_test.py` as `plotting_utils_review_tmp_test.py` against dev_agent code. `test_wrong_length_color_warns` FAILS ("DID NOT WARN"); 6 tests pass. Temp file deleted, `git status` clean.
- Tests assert exact results: the warning message match `length 4`, the stored colour `(0, 0, 0, 255)`, and no warning under `simplefilter("error")` for 3-tuples and for the default `PlotColors()` (conditions 2 and 3). `test_iterable` is unchanged (condition 6).
- Default config `plot_colors` (resources config_template, line 34) holds only 3-element lists, so `PlotColors()` does not warn.
- Unverified: I did not run the branch tests against branch code (that needs a checkout). The specialist handoff reports 731 passed on pyqt6 and pyside6, and plotting/utils.py coverage going from 87% to 90%. pymodaq_gui theming/viewer tests are unverified: the handoff reports a PyQt6 segfault in `theming_test::test_viewer2d_histograms_follow` that was not compared with the base, already filed as a run finding.

summary: PlotColors.check_color now raises an explicit TypeError for non-iterable colours and gives a UserWarning, while still accepting the colour, when a colour does not have 3 elements; one fix is needed first so the length check does not use up one-shot iterator colours.
