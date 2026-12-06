verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq-014 r2 (run 2026-12-07-merge-T-pymodaq-014-r2)
Branch agent/pymodaq/uiux/2026-12-06-feedback-when-the, head 39d7f5b61, 2 files, +14/-1 (rebased on dev_agent).

## r1 findings
- shared_ui.py:70 icon stays red after the untick: FIXED. The branch calls `self.get_action('scripting').set_icon()`
  after `setChecked(False)` (shared_ui.py:71); `set_icon` (action_manager.py:114-117) picks `icon_unchecked` when not checked.
- no test for the fix: FIXED. `test_scripting_action_is_unticked_with_its_icon_when_leco_is_unavailable`
  (shared_ui_plugin_manager_test.py:56) triggers the action and asserts `not isChecked()`, icon cacheKey equals
  `icon_unchecked`, and the warning text in caplog.

## Checks
1. Task match: warning + untick (+ icon refresh, needed for the untick to be visible) in the non-LECO branch of
   `switch_scripting`, 'leco' tooltip reworded, one test added. Nothing else; dashboard.py:288 untouched.
   `merge_gate.py lint`: LINT OK (15 changed lines, product files only, trailers present).
2. Correctness: `logger` defined at shared_ui.py:18. `setChecked` does not emit `triggered`, so no re-entry. LECO branch
   unchanged. Only caller of `switch_scripting` is `connect_things` (verified in r1, code unchanged there).
3. Behaviour/API: no public name, signature or default changed. Intended behaviour change: WARNING log, action unticked
   with its unchecked icon when the app is not a LECOComponentMixin; tooltip text changed.
4. Tests: branch test file copied as shared_ui_plugin_manager_review_tmp_test.py and run against dev_agent code:
   the new test FAILS under PyQt6 and PySide6 (other 2 pass); temp file deleted, `git status` clean.
   Same file against the branch code (git archive export, PYTHONPATH, `shared_ui.__file__` confirmed from the export):
   3 passed under PyQt6 and PySide6. Assertions are exact.
5. Docs: tooltip claim (starts a local coordinator so scripts can connect) matches `start_coordinator` (checked in r1).

## Findings
none

summary: Warns and unticks the "Enable scripting" action (with its icon reset) when the application cannot be controlled through LECO, rewords the "Run Leco Coordinator" tooltip, and adds a test that fails without the fix.
