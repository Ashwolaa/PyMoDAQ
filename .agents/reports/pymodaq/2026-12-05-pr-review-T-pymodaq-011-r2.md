verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq-011 r2 (branch agent/pymodaq/refactor/2026-12-05-none-sentinel-for)

Merge run: 2026-12-05-merge-T-pymodaq-011-r2. Single commit 7456d8a44 (rebased), Agent-Run trailer present.

## Previous report (r1, approve)
- r1 had no findings against the diff. Its one `outside:` line (duplicate PIDRunner IndexError finding,
  findings.jsonl lines 50 and 63) is filed in findings.jsonl line 65 (kind review). Nothing left open.
- `git patch-id` of 7456d8a44 equals that of r1's commit 9c8ba2a19 (469dc9b6...): the rebase did not change the patch.

## 1. Task match and drift
- Exactly the 4 planned signatures: BatchManager.__init__ (batchscan_manager.py:37-38), BatchScanner.__init__ (:232),
  PIDRunner.__init__ setpoints/params (pid_controller.py:784-785). Other hunks: `Optional` added to each file's
  existing `typing` import line only.
- Bodies use `x = [] if x is None else x` / `{} if params is None else params` (not `x or []`), as planned.
- No reformatting of untouched lines.
- PIDRunner IndexError (pid_controller.py:809 `setpoints[ind]`, :832 `setpoints[0]` on branch) left untouched; filed
  in findings.jsonl (lines 50, 63).
- `merge_gate.py lint`: LINT OK, 19 changed lines, product files only, trailers present.

## 2. Correctness
- pid_controller.py:797-798: sentinels resolved right after super().__init__(), before first use of setpoints (:809)
  and params (:825, :831).
- batchscan_manager.py:40-41, :234-235: resolved before ModulesManager(...) / BatchManager(...).
- Callers (grep packages/): pid_controller.py:288, daq_scan.py:593, batchscan_manager.py __main__ (:320, :332) all pass
  explicit arguments; unaffected.
- Defaults were never mutated in these bodies, so default-call behaviour is unchanged.

## 3. Behaviour and API
- Names, order, keywords unchanged; defaults [] -> None with Optional hints. No new exception, warning or return
  change. Hard rule 1 not touched.

## 4. Tests
- Refactor, not a bug fix: no test required. No test under packages/*/tests references BatchManager, BatchScanner
  or PIDRunner (verified in r1 by grep; unchanged since).

## 5. Docs and docstrings
- No docstring changed.

summary: Replaces the mutable list/dict default arguments of BatchManager, BatchScanner and PIDRunner with a None sentinel (Optional hints), keeping signatures and default-call behaviour unchanged.
