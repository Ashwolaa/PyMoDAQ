# Handoff: pymodaq (2026-12-06, /optimize-run T-pymodaq-014)

## Done
- T-pymodaq-014 (agent/pymodaq/uiux/2026-12-06-feedback-when-the, 48aa1d01e): shared_ui.py `switch_scripting` now logs a warning
  and unticks the action when the app is not a LECOComponentMixin; 'leco' tooltip reworded. 5 changed lines.
- Checks: flake8 blocking, layering, merge_gate lint ok; pyqt6 942 passed; pyside6 941 passed + 1 flaky
  (extension_loading_test.py::test_load_with_an_experiment_applied[DataMixer], green on rerun, recorded).

## Caveats
- Specialist added no repo test and took no screenshots; verified with a throwaway stub script only.
- dashboard.py:288 (scripting fan-out to every device) deliberately left out: unverified, behaviour change.

## Blocked
- T-pymodaq-002, -006, -008, -016 (see plans). Nothing new.

## Awaiting the human
- PRs #54, #55, #59 (UI scope, no auto-merge).

## Next step
- `/optimize-merge T-pymodaq-014` (pr-reviewer, then PR; it touches a UI scope so it will wait for the human).
