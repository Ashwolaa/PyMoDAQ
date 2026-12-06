verdict: changes
public_api: yes
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq_gui-009 r1 (branch agent/pymodaq_gui/uiux/2026-12-06, run 2026-12-06-merge-T-pymodaq_gui-009-r1)

## Checks done
- `merge_gate.py lint`: LINT OK (64 changed lines, product files only, trailers present).
- Task match: DEFAULT_STATES is still a module-level list with the same names, order and hex values (multistate_led.py:20-23);
  StatusPalette CRITICAL / IDLE are resolved only when `states is None` (multistate_led.py:99) and at led.py:21,82; fallbacks
  equal status_palette.py `_DEFINITIONS` (#c80000 / #00b400); "visually matches QLED" wording dropped; test_multistate_led.py:13
  kept; action_led.py:5 untouched; before/after renders light and dark exist (.agents/reports/pymodaq_gui/T009_*.png). No drift
  or reformatting of untouched lines.
- Import-cycle comment (multistate_led.py:28) holds: status_palette -> styling -> utils.widgets.painter_utils runs
  utils/widgets/__init__ -> multistate_led, so a top-level import would cycle.
- Branch code (temp detached worktree, removed): tests/utils/widgets + tests/parameter_test, 217 passed / 3 skipped under
  PyQt6 and PySide6 offscreen.
- Branch test file against dev_agent code (PyQt6 and PySide6): only `test_default_colours_follow_theme_change` fails;
  the 9 others pass. `git status` clean afterwards.
- Behaviour: in a themed app the default LED / LED parameter colours now follow the theme (intended, hard rule 6).

## Findings (fixable)
1. packages/pymodaq_gui/src/pymodaq_gui/utils/widgets/multistate_led.py:26 | new public function `default_states` (no
   underscore) was not asked by the task and becomes plugin-visible API surface; rename to `_default_states`
   (and the import/uses at led.py:8,21,82).
2. packages/pymodaq_gui/tests/utils/widgets/test_multistate_led.py:61 | restore leaks global state: qt_themes `Theme` has no
   `.name` attribute (verified), so the `finally` always sets 'catppuccin_mocha' (also when no theme was set) and
   `set_theme` default `style='fusion'` changes the app style for later tests. Use `qt_themes.set_theme(previous, style=None)`
   and `style=None` on the two set calls, as tests/managers/manager_base_test.py:13-23 does.
3. packages/pymodaq_gui/tests/utils/widgets/test_multistate_led.py:46 | `test_default_colours_come_from_status_palette`
   passes on dev_agent (no theme set -> palette fallback equals the old hex), so it proves nothing; set a theme in it
   (with the restore of finding 2) so it compares against a theme colour different from the hex fallback.

summary: MultistateLED and the LED parameters now take their default red/green from StatusPalette (CRITICAL/IDLE) so they follow the theme, keeping DEFAULT_STATES as the hex fallbacks; needs a private helper name and a leak-free theme test before merge.
