verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq-011 r1 (branch agent/pymodaq/refactor/2026-12-05-none-sentinel-for)

Merge run: 2026-12-05-merge-T-pymodaq-011-r1. Single commit 9c8ba2a19, Agent-Run trailer present.

## 1. Task match and drift
- Exactly the 4 planned signatures: BatchManager.__init__ (batchscan_manager.py:37), BatchScanner.__init__ (:232),
  PIDRunner.__init__ setpoints/params (pid_controller.py:784-785). No other hunks besides the `Optional` import
  added to each file's existing `typing` import line.
- Body uses `x = [] if x is None else x` / `{} if params is None else params`, as the plan requires (not `x or []`).
- No reformatting of untouched lines; BatchManager signature wrapped to a second line only because it grew.
- PIDRunner IndexError (:809/:832 on branch) left untouched, as required; it is filed in findings.jsonl
  (keys `pid_controller.py:PIDRunner|default setpoints IndexError` and `pid_controller.py|pidrunner-default-setpoints-indexerror`,
  two entries for the same problem).
- `merge_gate.py lint`: LINT OK, 19 changed lines, product files only, trailers present.

## 2. Correctness
- pid_controller.py:797-798: sentinels resolved right after super().__init__(), before the first use of setpoints
  (:809) and params (:825, :831). Correct.
- batchscan_manager.py:40-41 and :234-235: resolved before ModulesManager(detectors, actuators) / BatchManager(...).
  ModulesManager.__init__ (modules/modules_manager.py) already maps None to [] itself, so even the BatchScanner
  normalisation is redundant but harmless.
- Callers: pid_controller.py:288 passes setpoints= and params= explicitly; daq_scan.py:593 passes both lists;
  batchscan_manager.py __main__ passes lists. None are affected.
- Defaults were never mutated in these bodies (verified), so no observable behaviour change for default calls.
  Only widening: an explicit None is now accepted instead of failing (PIDRunner) — not a contract change.

## 3. Behaviour and API
- Names, order, keywords unchanged; defaults [] -> None with Optional hints. Calls with omitted arguments behave
  the same. No new exception, warning or return change. Hard rule 1 not touched.

## 4. Tests
- Refactor, not a bug fix: no test required (fails_without_fix n/a). No test in packages/*/tests references
  BatchManager, BatchScanner or PIDRunner (grep), so the change is not covered by any unit test.

## 5. Docs and docstrings
- No docstring changed. PIDRunner docstring still lists only `params` (pre-existing, not in scope).

outside: .agents/findings.jsonl:pid_controller.py PIDRunner|duplicate finding | PIDRunner default-setpoints IndexError is filed twice under two different keys (lines 50 and 63)
summary: Replaces the mutable list/dict default arguments of BatchManager, BatchScanner and PIDRunner with a None sentinel (Optional hints), keeping signatures and default-call behaviour unchanged.
