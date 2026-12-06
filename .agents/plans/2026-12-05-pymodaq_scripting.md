# Plan: pymodaq_scripting — 2026-12-05
base commit: 92adfb700b76ab388812f8c44a34a8a2a9d98eb4   mode: run
scan: .agents/scans/pymodaq_scripting-eaeb8043f96f.md (sha256 71200d1d0a1aa15ded870a930109a0d915d1b5c71a649b1655191d769056f388)
order (decider-arbiter, binding): T-004 before T-005 (both edit utils.py); T-005 starts from dev_agent after T-004 merged and re-reads its line numbers.

## T-pymodaq_scripting-003 Wire pymodaq_scripting into the API reference and fix the scripting guide
- scope: docs + pymodaq_scripting   specialty: docs
- risk: low
- files: `docs/automodule.py:14` (add "pymodaq_scripting" to the sphinx-apidoc list), `docs/src/api/api_doc.rst:14-16` (toctree line `/api/pymodaq_scripting/pymodaq_scripting`), `docs/src/user_folder/scripting.rst:44-45`, `docs/src/user_folder/scripting.rst:13`, `docs/src/user_folder/scripting.rst:159-182`, `packages/pymodaq_scripting/src/pymodaq_scripting/devices.py:22`
- do: no hand-written utility_api page (utility_api pages use :no-index:, links stay broken); generated apidoc is not committed.
  Guide: note that move_home/move_abs/move_rel/stop_move share one future and a superseded one never completes (utils.py:194-234);
  fix the misplaced "and" (44-45); without pymodaq a move resolves to DataRaw (utils.py:237,245, verified by compat-risk);
  run or soften the scan example (`base + Q_('90°')`, `(target-base)/step`, `.quantities[0].m[0]`) and the `coordinator` command (say "unverified" if not run).
  Docstring devices.py:22: keep "four", name the four calls (move_home, move_abs, move_rel, stop_move).
  Edit only the named lines (hard rule 5). Docs build must add no warning; on duplicate-object warnings add an EXCLUDED entry as for pymodaq_gui (automodule.py:7-9).
- finding: no-autodoc-pymodaq-scripting
- verdicts: decider-compat-risk: approve (round 2, revised task) — no public name touched, files not generated, CI installs the package; decider-triage: approve (round 2) — round-1 veto of a utility_api page answered by the apidoc wiring
- status: done — PR #49 open, awaiting the human: a decider vetoed or blocked it in the plan; plan shows 1 approving decider(s), 2 needed

## T-pymodaq_scripting-004 Deduplicate LECOActuatorWrapper.move_abs/move_rel; drop dead example variable
- scope: pymodaq_scripting   specialty: refactor
- risk: low
- files: `packages/pymodaq_scripting/src/pymodaq_scripting/utils.py:203-225`, `packages/pymodaq_scripting/src/pymodaq_scripting/examples/simple_script.py:13`
- do: private `_ask_move(rpc_name, value)` keeping order value_to_data_actuator -> set_remote_name() -> ask_rpc(rpc_name, position=None, additional_payload=[...]) and returning the same future stored in `_move_done_future`; public signatures unchanged; move_home/stop_move left out; no locking here. Delete unused `acquisitions = []`.
- verdicts: decider-compat-risk: approve — private helper, callers devices.py:71/85 pass through, no test or docs reference; decider-triage: approve — clone is line-for-line, tiny diff
- status: done — PR #51 merged (auto: low risk, approved by decider-compat-risk, decider-triage, reviewer approve, 21 lines, no tests/UI/API)

## T-pymodaq_scripting-005 Fix lost-update race on `_move_done_future` / `_send_position_future`
- scope: pymodaq_scripting   specialty: test-quality
- risk: medium
- files: `packages/pymodaq_scripting/src/pymodaq_scripting/utils.py:185-250` (after T-004: _ask_move, move_home, stop_move, get_actuator_value, send_position, set_move_done), `packages/pymodaq_scripting/tests/test_devices.py` (new tests)
- do: callbacks run on pyleco's listener thread (utils.py:101 -> pyleco listener.py:101-108, verified by both decisioners), so the race is real.
  Deterministic test first (must fail on dev_agent): register add_done_callback on future A that starts a new move (stores B), call set_move_done directly with Listener/Director patched in pymodaq_scripting.utils; assert `_move_done_future is B`. Same for send_position.
  Fix: threading.Lock; take the future under the lock, set_result outside it, clear only `if self._move_done_future is fut`; every swap site under the same lock. No timing-based test. Coverage diff attached; checks under pyqt6 and pyside6.
  Out of scope (filed): same pattern on other futures and no request id (finding scripting-future-race-other-futures).
- verdicts: decider-compat-risk: approve — private attributes only, Future return types unchanged; decider-test-change: approve (conditional) — pure test addition, deterministic interleaving via done-callback
- status: done — PR #56 open, awaiting the human: registry risk is medium; plan risk is medium; touches tests: packages/pymodaq_scripting/tests/test_devices.py

## Dropped by triage
- vulture DataActuator imports devices.py:13, utils.py:18: TYPE_CHECKING-only, whitelisted layering_test.py:31-32.
- vulture `parameter` utils.py:167: RPC callback signature (registered utils.py:139).
- jscpd devices.py:99-120 vs 172-193 (get_settings/set_settings): one-line delegations with differing docstrings.
- ruff I001/W292/UP037: hard rule 5; UP037 quotes needed for TYPE_CHECKING names.
- performance: no processEvents/QThread/timers in scope.
- handoff items: shared_ui.py:46 tooltip belongs to scope pymodaq; star-import submodule names: external use unverified, no task.
