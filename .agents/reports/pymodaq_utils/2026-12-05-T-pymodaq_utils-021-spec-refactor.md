# T-pymodaq_utils-021 spec-refactor (run 2026-12-05-run-T-pymodaq_utils-021)

Branch agent/pymodaq_utils/refactor/2026-12-05, commit 2cf86e42582104478e196aef337f48e898d74009 (not pushed).

## Enum verification: PASS (no veto)
- `git log -S "UPDATE_STATUS = 'update_status'" -- src/pymodaq/control_modules/thread_commands.py`:
  first commit a732b00c5 (2025-03-14, "moving ThreadCommands in dedicated module to avoid circular imports").
- `git tag --contains a732b00c5` earliest: 5.1.0.alpha, 5.1.0.
- `git show 5.1.0:src/pymodaq/control_modules/thread_commands.py`: class ThreadStatus(StrEnum), UPDATE_STATUS = 'update_status' (line 13).
- `git show 5.2.0:packages/pymodaq/src/pymodaq/control_modules/thread_commands.py`: same (line 23).
- Scaffold target per rules.py PMQ107 hint: pymodaq>=5.2.0, so the enum is present. 5.0.x lacked the module (not targeted).

## Diff (2 files, +15/-5)
- scaffold.py: `from pymodaq.control_modules.thread_commands import ThreadStatus` added to the MOVE and VIEWER
  template headers (template text only); 5 lines `ThreadCommand('Update_Status', ['...'])` ->
  `ThreadCommand(ThreadStatus.UPDATE_STATUS, 'Some info you want to log')`. No other line touched.
- tests/plugin_scaffold_test.py: new test_template_emits_thread_status, parametrized over all KINDS: no
  'Update_Status', has the import, has the new emit call.

## Tests
- Before: pytest tests/plugin_scaffold_test.py: 3 passed. After: 8 passed.
- flake8 blocking selection (E9,F63,F7,F82) on touched files: 0.
- Full flake8 (max-line-length 120): only E501 at scaffold.py:3 and :8, pre-existing docstring lines, untouched.
- Extra: generated files for all 5 kinds py_compile OK; `from pymodaq.control_modules.thread_commands import ThreadStatus` resolves in the env.
- Not run: layering_test (no real import added to pymodaq_utils; template strings only).
