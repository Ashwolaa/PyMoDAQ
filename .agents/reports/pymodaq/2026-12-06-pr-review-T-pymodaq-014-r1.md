verdict: changes
public_api: no
behaviour_change: yes
fails_without_fix: no

# PR review T-pymodaq-014 r1 (run 2026-12-06-merge-T-pymodaq-014-r1)
Branch agent/pymodaq/uiux/2026-12-06-feedback-when-the, commit be32f4f69, 1 file, +4/-1.

## Checks
1. Task match: the diff does what the task asks (warning + setChecked(False) in the non-LECO branch of
   `switch_scripting`, 'leco' tooltip reworded), nothing else; dashboard.py:288 left alone as asked.
   `merge_gate.py lint`: LINT OK (5 changed lines, product files only, trailers present).
2. Correctness: `connect_action` uses `triggered` (action_manager.py:1379); `setChecked` does not emit `triggered`, so
   no re-entry into `switch_scripting`. Callers: only `connect_things` (shared_ui.py:59). LECO branch unchanged.
3. Behaviour/API: no public name, signature or default changes. Behaviour change (intended): new WARNING log, action
   unticked when the app is not a LECOComponentMixin; tooltip text changed.
4. Tests: the branch adds no test (no test file changed), so there is nothing to run against dev_agent.
5. Docs: tooltip claim checked against `start_coordinator` / `run_coordinator` (utils.py:60-74): starts a local
   pyleco coordinator, or does nothing if one is already running. Accurate enough.

## Findings
- packages/pymodaq/src/pymodaq/utils/shared_ui.py:70 | the icon stays the red "checked" icon after the untick.
  The action was built from a string icon with icon_checked, so `QAction._build_icons` (action_manager.py:96-98)
  connects `triggered -> set_icon()` before `switch_scripting` is connected. set_icon runs first, with checked=True,
  and then `setChecked(False)` does not refresh the icon. Verified offscreen (PyQt6) with the branch's
  `switch_scripting`: after `trigger()`, `isChecked()` is False but `icon() is icon_checked`.
  Fix: call `self.get_action('scripting').set_icon()` after `setChecked(False)`.
- packages/pymodaq/tests/utils/ | no test for the fix. Add one, for example in shared_ui_plugin_manager_test.py with
  its `shared_ui` fixture (the wrapped QMainWindow is not a LECOComponentMixin). It should trigger the 'scripting'
  action and assert three things: `isChecked() is False`; the icon equals `icon_unchecked` (cacheKey); and the
  warning is logged (caplog). The test must fail on dev_agent.

summary: Warns and unticks the "Enable scripting" action when the application cannot be controlled through LECO, and rewords the "Run Leco Coordinator" tooltip.
