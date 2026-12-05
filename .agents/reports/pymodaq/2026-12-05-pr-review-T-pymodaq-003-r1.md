verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: n/a

# PR review T-pymodaq-003 r1 (run 2026-12-05-merge-T-pymodaq-003-r1)
Branch agent/pymodaq/hygiene/2026-12-05-move-return-out, head fb89e139a, 4 files, +10/-12.

## Task match and drift
- `merge_gate.py lint --branch ... --task-id T-pymodaq-003`: LINT OK (22 changed lines, product files only, trailers present).
- The diff matches the task notes exactly: return moved after the try in all four helpers; outer `except ModuleNotFoundError` widened to `except Exception as e` + `logger.warning(str(e))` in ui_utils.py and scanner/utils.py; module logger added to ui_utils.py (it had none; scanner/utils.py already had one at :21); factory.py and element_factory.py only lose the `finally:`. Inner `except (ModuleNotFoundError, Exception)` left untouched. No other lines touched, no reformatting.

## Correctness
- packages/pymodaq/src/pymodaq/utils/scanner/utils.py:42-44 — checked by running the branch function: `register_scanner('pymodaq.utils.scanner')` returns the same 4 built-in modules; `register_scanner('does_not_exist_pkg')` returns `[]` and logs one warning. Return values unchanged.
- packages/pymodaq/src/pymodaq/control_modules/ui_utils.py:373-375 — same structure; `logger` defined at :26 before use; the name `logger` was not previously defined in the module (grep), no shadowing.
- packages/pymodaq/src/pymodaq/extensions/sequencer/utilities/choice_models/factory.py:28 and element_factory.py:63 — outer `except Exception` already logged; return now after the try, same values.
- All four branch files compile with `python -W error` (Python 3.14): no PEP 765 SyntaxWarning. On dev_agent, `-W error::SyntaxWarning` makes `import pymodaq` fail at ui_utils.py:374, which confirms the task's motive.
- Callers: register_uis (pymodaq/__init__.py:62, built-in module only), register_scanner (scanner/utils.py:49,52, built-in + `pymodaq.scanners` entry points), register_elements (sequencer/__init__.py:11), register_choice_models (no caller in packages/). None expects an exception; none is newly raised for `Exception` subclasses.

## Behaviour and API
- No public name, signature, default or return value changes.
- behaviour_change yes, both minor and asked for by the task block: (a) a missing `<parent>.uis` / `<parent>.scanners` package (ModuleNotFoundError) now logs a warning where it was silent; (b) BaseException (KeyboardInterrupt, SystemExit) raised during discovery now propagates instead of being swallowed by the `return` in `finally` — the intended PEP 765 fix. In this env no `pymodaq.scanners` entry point is installed, so no new startup warnings here; a third-party plugin that declares that entry point without a `.scanners` subpackage would now see one warning (unverified for real plugins).

## Tests
- Hygiene task, not a bug fix: no new test needed (fails_without_fix n/a). scanners_test.py::test_register_scanner is unchanged; the caller reports it passing in the full pyqt6/pyside6 runs (I did not rerun the suite). The inline check above exercises the branch function directly.

## Docs
- No docs or docstrings changed. Commit message claims match the diff.

summary: Moves the `return` out of `finally` in four plugin-discovery helpers (PEP 765 / B012), keeping the same return values and swallowing ordinary errors with a logged warning instead of silently.
