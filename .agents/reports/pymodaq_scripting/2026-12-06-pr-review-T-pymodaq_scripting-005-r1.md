verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq_scripting-005 r1 (run 2026-12-06-merge-T-pymodaq_scripting-005-r1)
Branch agent/pymodaq_scripting/test-quality/2026-12-06, one commit cd98de697 (Agent-Run trailer present).
Diff: utils.py +28/-11, tests/test_devices.py +49/-1 (the -1/+1 is only the missing final newline of the last line).

## 1. Task match and drift
- `merge_gate.py lint`: LINT OK, 89 changed lines, product files only, trailers present.
- Diff matches the plan's `do:` line: a `threading.Lock`, future read under the lock, `set_result` outside it,
  clear only `if self._<x>_future is fut`; every swap site (get_actuator_value, move_home, _ask_move, stop_move)
  takes the same lock. Deterministic done-callback tests, no timing. Other futures (_settings_future) left alone, as
  the plan says (already filed as scripting-future-race-other-futures). The behaviour change is what the task asks, so not drift.
- No reformatting of untouched lines (hard rule 5).

## 2. Correctness
- utils.py:238-264: `concurrent.futures.Future.set_result` runs done callbacks synchronously, so a callback that starts a new
  move used to have its future overwritten by `= None`; the identity check fixes that. Checked against both thread
  orders: a swap by the caller thread between snapshot and clear is kept, because the clear is skipped.
- Old `except AttributeError` (future None) is replaced by an early `return`: same result. The deserializer still runs before, as it did.
- Small change: with InvalidStateError (future cancelled or already resolved) the attribute is now cleared, where the old code
  left it in place. These are private attributes and no caller reads them (Grep over packages/: only utils.py). The new behaviour is harmless and arguably better.
- Callers: the methods are registered as listener RPCs (utils.py:182-183). Their signatures did not change. No new exception reaches callers.

## 3. Behaviour and API
- No public name, signature, default or return type changed. `_futures_lock` and the futures are private.
  pymodaq's daq_move_LECODirector.send_position/set_move_done are separate methods, untouched.

## 4. Tests (hard rule 2)
- No test deleted or weakened: test_has_devices is unchanged (only the final newline was added).
- Branch test file run against dev_agent code (copied as tests/test_devices_review_tmp_test.py, then deleted; git status clean):
  test_set_move_done_keeps_move_started_in_callback FAILED, test_send_position_keeps_request_started_in_callback FAILED
  (`assert None is <Future pending>`), test_callbacks_without_pending_future_are_ignored and test_has_devices passed.
- Branch tests against the branch's utils.py (copy in a temp dir): 4 passed.
- The asserts check exact values: identity of the stored future, `first.result() == "value"`, and that the new future is still pending.
- Unverified: the coverage diff the plan mentions, and the pyqt6/pyside6 runs (these tests use no Qt).

## Findings (non-blocking)
- packages/pymodaq_scripting/tests/test_devices.py:10-13: `import pytest`/`mock`/`scripting_utils` are placed after
  test_has_devices instead of at the top of the module (pycodestyle E402). flake8's blocking selection does not flag it. It is a style nit and does not block the merge.

## 5. Docs and docstrings
- Only one new comment (utils.py:180). It says callbacks run on the listener thread, matching the plan's verified pyleco path (I did not re-read the pyleco source).

summary: Fix a lost-update race in LECOActuatorWrapper where a move/position future started inside a done-callback was overwritten with None, guarding the swap with a lock and an identity check, with two deterministic regression tests that fail without the fix.
