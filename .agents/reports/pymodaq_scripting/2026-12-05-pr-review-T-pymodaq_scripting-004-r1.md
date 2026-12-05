verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

Run: 2026-12-05-merge-T-pymodaq_scripting-004-r1
Branch: agent/pymodaq_scripting/refactor/2026-12-05 (1 commit 171a3c0f, Agent-Run trailer present), 21 changed lines.

## Checks
1. Task match / drift: diff matches the plan block exactly. `_ask_move(rpc_name, value)` added at
   packages/pymodaq_scripting/src/pymodaq_scripting/utils.py:203 keeps the order Future() -> `_move_done_future = future`
   -> value_to_data_actuator -> serializer -> set_remote_name() -> ask_rpc(rpc_name, position=None,
   additional_payload=[serialize(value)]) -> return the same future. move_abs/move_rel (utils.py:216,219) only delegate
   with "move_abs"/"move_rel". move_home/stop_move untouched, no locking added. `acquisitions = []` removed from
   examples/simple_script.py (no remaining reference in that file, verified). No reformatting of untouched lines.
   `merge_gate.py lint`: LINT OK (21 changed lines, product files only, trailers present).
2. Correctness: body is line-for-line identical to the two removed methods except the rpc name parameter. Callers
   devices.py:71 (move_abs) and devices.py:85 (move_rel) pass through unchanged. Branch utils.py compiles; flake8
   (E9,F63,F7,F82,F401,F841) clean on the branch file. `_ask_move` name not used anywhere else in packages/.
3. Behaviour and API: public signatures, return type (Future['DataActuator']), raised exceptions unchanged; only a new
   private method. Hard rule 1 not touched.
4. Tests: refactor, no bug fix -> n/a. Note: no test in packages/pymodaq_scripting/tests exercises move_abs/move_rel
   (grep verified), so the equivalence rests on reading the code; pytest on the branch not run by this review (unverified
   beyond compile/flake8; caller reports local checks green).
5. Docs: no docstrings or docs changed; commit message claims match the code.

## Findings
none

summary: Deduplicates LECOActuatorWrapper.move_abs/move_rel into a private `_ask_move` with identical statement order and drops an unused variable from the simple_script example; no behaviour or API change.
