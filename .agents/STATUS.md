# Consortium status — generated 2026-12-05 17:09 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `21f71e771`; 465 commits ahead of upstream/dev (82 files changed, 973 insertions(+), 297 deletions(-))
- today: runs 20/60, specialist_runs 9/30, prs_opened 8/20, reviews 9/30; outcomes: ok 20
- last /usage reading: 2026-12-05T16:09:26.097000+00:00  session 70% (resets Dec 5, 6:20pm (Europe/Paris))  week 86% (resets Dec 6, 12am (Europe/Paris))
- next cycle step: `run T-pymodaq_data-003 .agents/plans/2026-12-05-pymodaq_data.md`

## Needs you
- approve or drop **T-pymodaq_data-002** Unhandled ufunc operand gives NotImplemented instead of a confusing TypeError — proposed (`.agents/plans/2026-12-05-pymodaq_data.md`)
- approve or drop **T-pymodaq_data-004** file_copy timer race: a fired timer pops a newer one — proposed (`.agents/plans/2026-12-05-pymodaq_data.md`)
- approve or drop **T-pymodaq_data-005** Restore module names PR #16 removed (ureg, H5Backend) — proposed (`.agents/plans/2026-12-05-pymodaq_data.md`)
- approve or drop **T-pymodaq_utils-018** Session-wide config isolation for the pymodaq_utils tests — proposed (`.agents/plans/2026-12-05-pymodaq_utils.md`)
- approve or drop **T-pymodaq_utils-019** Reconcile on load, part 1: retyped keys, list->scalar, backups — proposed (`.agents/plans/2026-12-05-pymodaq_utils.md`)
- approve or drop **T-pymodaq_utils-020** Reconcile on load, part 2: snapshot, new defaults, migrations — proposed (`.agents/plans/2026-12-05-pymodaq_utils.md`)
- approve or drop **T-pymodaq_utils-021** Plugin scaffold emits ThreadStatus.UPDATE_STATUS — proposed (`.agents/plans/2026-12-05-pymodaq_utils.md`)
- grill pending: **pymodaq-managers-entrypoint** (pymodaq) — answer with `/optimize-grill pymodaq-managers-entrypoint`
- **T-pymodaq-010** — done — PR #40 open, awaiting the human: touches a UI scope: packages/pymodaq/src/pymodaq/control_modules/daq_viewer.py, packages/pymodaq/src/pymodaq/control_modules/move_utility_classes.py
- **T-pymodaq-011** — done — PR #41 open, awaiting the human: touches a UI scope: packages/pymodaq/src/pymodaq/extensions/pid/pid_controller.py, packages/pymodaq/src/pymodaq/utils/managers/batchscan_manager.py
- blocked: **T-pymodaq-002** — blocked — vetoed by both: qtpy has no PyQt6 QtStateMachine; owner to confirm states.py as a hard-rule-6 exception
- blocked: **T-pymodaq-006** — blocked — vetoed by both: not status colours; re-triage as a ThemeColor task if wanted
- blocked: **T-pymodaq-008** — blocked — vetoed by decider-test-change: fix as written weakens asserts; re-scope as root-cause task

## In flight
- T-pymodaq_data-003 Remove dead statements and add stacklevel to warnings — approved

## Open findings (go to the next /optimize-plan of their scope)
- [agents] A merge run that ends blocked before decide/gate cannot be closed (merge.py close: 'nothing decided yet'), so it gets no ledger line: both M12 runs on
- [agents] task.py checks waited ~20 min per attempt on a hung pytest (2% CPU) and the agent retried 3 times (~60 min) without a stack dump; add per-test timeout
- [agents] No notion of known-flaky tests: a flaky pyqt6 test (state_manager_test, 3 of 5 plain dev_agent runs) and the random pyside6 abort block merges as CI r
- [agents] findings.py add only accepts ci-upstream/review/run/plugin, and /optimize-research does not file its proposed tasks as findings, so research notes nev
- [agents] status.py next ranks a rework after fresh tasks, but a fresh task that depends on the blocked one (T-013 on T-012) is picked and refused: the wheel st
- [pymodaq_utils] task.py start (port-on-conflict path) writes registry.py on dev_agent then switches to the new branch with registry.jsonl uncommitted; checks refuses 
- [pymodaq_scripting] No autodoc page for pymodaq_scripting: :class:/:mod: targets in scripting docs do not resolve
- [pymodaq_gui] tests/managers/action_manager_test.py::test_icon_qt fails on base (PyQt6 and PySide6, offscreen)
- [pymodaq_gui] The 6 touched files still have other unused imports (e.g. roi.py LinearRegionItem, Slot; pixmap.py QByteArray, QObject; filter.py QtCore, roi_format),
- [pymodaq_gui] flake8 on pymodaq_gui prints SyntaxWarning invalid escape '\*' at <unknown>:457 (file not identified)
- [pymodaq] PySide6 pymodaq suite aborts randomly (rc 134) and task.py keeps only the last 400 chars, so the faulthandler stack is lost
- [pymodaq] CI tests-pymodaq.yml tests (ubuntu-latest, pyside6): crash (Fatal Python error: Segmentation), also on upstream/dev
- [pymodaq] PySide6 pymodaq suite aborted (core dump) after ~70 tests, green on rerun
- [pymodaq] dev_agent: legacy_to_current_test::test_page_is_up_to_date fails on the base itself; ci.py calls it NEW-FAILURE (not on upstream/dev), blocking every 
- [agents] task.py keeps only the last 400 chars of a crashed pytest run: the faulthandler stack is lost, and a pre-existing crash is never compared with the bas
- [pymodaq] closing_behaviour_test: two tests ERROR under PySide6 then pass on rerun
- [pymodaq] Scripting/LECO actions: silent no-op and stale wording
- [pymodaq] PIDRunner raises IndexError with default (empty) setpoints when Nsetpoints >= 1; :832 uses setpoints[0] for every PID
- [pymodaq] test_average_cannot_be_set_for_a_spread_scan failed then passed on rerun under PySide6
- [pymodaq] merge.py sync updates registry.jsonl without committing it, so merge.py start refuses the dirty worktree
- [pymodaq_data] hyperspy exporter crashes: data.data is a list, .reshape at hyperspy.py:57 and axes.items() at :64 raise
- [pymodaq_utils] entry-point groups pymodaq.h5_representations / h5_semantics (pymodaq_data representations.py:180) missing from plugin_tools checks.py:46-48, rules.py

## Recent runs
| run | command | outcome | min | out tok | note |
|---|---|---|---|---|---|
| 2026-12-05-merge-T-pymodaq-007-r1 | optimize-merge | ok | 12.1 | 5778 | T-pymodaq-007: done — PR #39 open, awaiting the human: touches a UI sc |
| 2026-12-05-run-T-pymodaq-010 | optimize-run | ok | 20.1 | 5203 | 5 raw status strings -> ThreadStatus enum members; pyqt6+pyside6 942 p |
| 2026-12-05-merge-T-pymodaq-010-r1 | optimize-merge | ok | 12.7 | 6430 | T-pymodaq-010: done — PR #40 open, awaiting the human: touches a UI sc |
| 2026-12-05-run-T-pymodaq-011 | optimize-run | ok | 16.3 | 6790 | 4 mutable defaults -> None sentinel; pyqt6 942 passed, pyside6 green ( |
| 2026-12-05-merge-T-pymodaq-011-r1 | optimize-merge | ok | 1.3 | 6400 | T-pymodaq-011: done — branch agent/pymodaq/refactor/2026-12-05-none-se |
| 2026-12-05-merge-T-pymodaq-011-r2 | optimize-merge | ok | 11.2 | 4745 | T-pymodaq-011: done — PR #41 open, awaiting the human: touches a UI sc |
| 2026-12-05-plan-pymodaq_utils | optimize-plan | ok | 4.5 | 83629 |  |
| 2026-12-05-run-T-pymodaq_utils-017 | optimize-run | ok | 1.3 | 3336 | ConfigError docstring covers wrong-type values; checks green |
| 2026-12-05-merge-T-pymodaq_utils-017-r1 | optimize-merge | ok | 4.3 | 4343 | T-pymodaq_utils-017: done — PR #42 merged (auto: low risk, approved by |
| 2026-12-05-plan-pymodaq_data | optimize-plan | ok | 6.3 | 87413 |  |

## Done so far
- tasks done: 44; PRs merged into dev_agent: 37
