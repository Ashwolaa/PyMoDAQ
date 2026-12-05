verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq-007 r1 (run 2026-12-05-merge-T-pymodaq-007-r1)
Branch agent/pymodaq/uiux/2026-12-05, 1 commit (63755be07), 1 file, +2/-1.

## 1. Task match and drift
- packages/pymodaq/src/pymodaq/utils/shared_ui.py:46-47: only the `tip` argument of `add_action("scripting", ...)` changes; key "scripting", label "Enable scripting", icons, colours, menu and handler unchanged. Matches the plan block; no other lines touched.
- `merge_gate.py lint --branch agent/pymodaq/uiux/2026-12-05 --task-id T-pymodaq-007`: LINT OK (3 changed lines, product files only, trailers present).

## 2. Correctness of the new wording (verified)
- Old claim "Also runs a Coordinator" was false: `switch_scripting` (shared_ui.py:62-67) only calls `connect_leco` and emits `_connect_leco_request`; `LECOComponentMixin.connect_leco` (utils/leco/pymodaq_listener.py:459-490) only creates/starts an `ActorListener` to host/port from `get_leco_host_port`; no coordinator is started.
- "Run Leco Coordinator" is the exact label of the `leco` action (shared_ui.py:50), connected to `start_coordinator` (:57).
- "started at startup": utils/leco/__init__.py:11-16 calls `start_coordinator()` when config `utils/network/leco-server/run_coordinator_at_startup` is true.
- Minor, not blocking: a coordinator started externally (`python -m pyleco.coordinators.coordinator`, mentioned in leco/daq_move_LECODirector.py:5-6) also works; the parenthetical lists the two in-app ways only, which is what the task asked.

## 3. Behaviour and API
- UI string only; no public name, signature, default, return value or exception changed. Hard rules 1-7 respected (no Qt import change, no reformatting, layering unaffected).

## 4. Tests
- n/a: tooltip text, no behaviour fix. No test references the tooltip text (grep of packages/pymodaq/tests).

## 5. Docs
- No doc page quotes the old tooltip (grep of packages/ and docs/ for "Also runs a Coordinator": only the changed line).

summary: Corrects the "Enable scripting" tooltip: it connects this component to an already running LECO Coordinator (started via "Run Leco Coordinator" or at startup) instead of claiming to run one.
