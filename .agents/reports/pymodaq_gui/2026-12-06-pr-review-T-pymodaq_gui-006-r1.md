verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: no

# PR review T-pymodaq_gui-006 r1 (run 2026-12-06-merge-T-pymodaq_gui-006-r1)
branch: agent/pymodaq_gui/hygiene/2026-12-06-remove-the-return (1 commit, d60dc5843), 30+/3-

## Checks
1. Task match / drift: diff = exactly the three hunks the task names plus one new test file. No other lines
   touched. `merge_gate.py lint`: LINT OK (33 changed lines, product files only, trailers present).
2. Correctness (verified):
   - viewerND.py:374-376 (UniformDataDisplayer.get_nav_data) and :515-517 (SpreadDataDisplayer.get_nav_data):
     `finally:` removed, `return navigator_data` now in `except Exception`. `navigator_data = None` is the first
     statement in `try`, so it is always bound in the except path. Normal path returns inside `try` as before;
     Exception path returns the same value and logs the same warning. Only difference: BaseException
     (KeyboardInterrupt, SystemExit) is no longer swallowed by the finally-return, which is the point of the task.
     Callers viewerND.py:330 and :465 unchanged in contract.
   - action_manager.py:386 bare `except:` -> `except Exception:`, returns None as before for any Exception;
     sole caller action_manager.py:773 unaffected.
   - On Python 3.14 dev_agent's viewerND.py raises `SyntaxError: 'return' in a 'finally' block` under
     `-W error` (PEP 765 SyntaxWarning); the branch version compiles cleanly under `-W error::SyntaxWarning`.
3. Behaviour/API: no name, signature, default, return value or warning changes for Exception paths.
   behaviour_change marked no: the only change (BaseException propagation) is the task's intended hygiene fix.
4. Tests: new tests/plotting_test/data_viewers_test/viewerND_nav_data_test.py, parametrized over both displayers,
   asserts processor called, `res is None` and the exact warning text.
   - Against dev_agent code (tmp copy, PyQt6 and PySide6 offscreen): 2 passed -> fails_without_fix: no. Expected:
     this is a behaviour-preserving hygiene change, the test is a guard, not a bug-fix reproducer.
   - Against branch code (git archive export on PYTHONPATH): new test + viewerND_test.py + action_manager_test.py:
     56 passed, 1 failed under both bindings; the failure is test_icon_qt, pre-existing on base (task T-pymodaq_gui-008).
   - Mutant (except Exception -> except ZeroDivisionError on branch code): 2 failed -> the condition "failing if the
     except branch is removed" holds.
   - Temp file deleted; `git status` clean.
   - Coverage of both files: unverified (not measured); no lines were removed from exercised paths, a test was added.
5. Docs/docstrings: none changed; addwidget docstring ("None if it could not be created") still matches.

## Findings
none

outside: packages/pymodaq_gui/src/pymodaq_gui/h5modules/browsing.py:192|addwidget-typo | `vLayout.addwidget(label2D)` should be `addWidget` (AttributeError when a node has pixmap2D; reachability unverified)

summary: Removes the return-in-finally (SyntaxWarning on Python 3.14) in both ViewerND get_nav_data methods and narrows a bare except in addwidget, with a regression test on the except path; same results for every Exception.
