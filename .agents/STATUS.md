# Consortium status — generated 2026-12-05 20:46 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `c696385e6`; 529 commits ahead of upstream/dev (85 files changed, 1035 insertions(+), 318 deletions(-))
- today: runs 41/60, specialist_runs 18/30, prs_opened 17/20, reviews 18/30; outcomes: ok 41
- last /usage reading: 2026-12-05T19:45:57.636000+00:00  session 80% (resets Dec 5, 11:20pm (Europe/Paris))  week 94% (resets Dec 6, 12am (Europe/Paris))
- next cycle step: `plan pymodaq_gui`

## Needs you
- approve or drop **T-pymodaq_scripting-005** Fix lost-update race on `_move_done_future` / `_send_position_future` — proposed (`.agents/plans/2026-12-05-pymodaq_scripting.md`)
- grill pending: **pymodaq-managers-entrypoint** (pymodaq) — answer with `/optimize-grill pymodaq-managers-entrypoint`
- **T-pymodaq_data-002** — done — PR #46 open, awaiting the human: reviewer: public_api yes; touches tests: packages/pymodaq_data/tests/data_test.py
- **T-pymodaq_data-004** — done — PR #47 open, awaiting the human: registry risk is medium; plan risk is medium; touches tests: packages/pymodaq_data/tests/h5module_test/file_copy_test.py
- **T-pymodaq_data-005** — done — PR #48 open, awaiting the human: reviewer: public_api yes; touches tests: packages/pymodaq_data/tests/reexports_test.py
- **T-pymodaq_utils-019** — done — PR #50 open, awaiting the human: registry risk is high; plan risk is high; touches tests: packages/pymodaq_utils/tests/config_schema_test.py; touches a UI scope: packages/pymodaq/src/pymodaq/ut
- **T-pymodaq_utils-021** — done — PR #45 open, awaiting the human: touches tests: packages/pymodaq_utils/tests/plugin_scaffold_test.py
- blocked: **T-pymodaq-002** — blocked — vetoed by both: qtpy has no PyQt6 QtStateMachine; owner to confirm states.py as a hard-rule-6 exception
- blocked: **T-pymodaq-006** — blocked — vetoed by both: not status colours; re-triage as a ThemeColor task if wanted
- blocked: **T-pymodaq-008** — blocked — vetoed by decider-test-change: fix as written weakens asserts; re-scope as root-cause task
- blocked: **T-pymodaq_scripting-003** — blocked — PR CI red: NEW-FAILURE pymodaq_scripting | tests (ubuntu-latest, 3.11) | exit 100 | gh run view 47555277263 --log-failed -R Ashwolaa/PyMoDAQ
- blocked: **T-pymodaq_scripting-004** — blocked — PR CI red: NEW-FAILURE pymodaq_scripting | tests (ubuntu-latest, 3.14) | exit 100 | gh run view 47560776742 --log-failed -R Ashwolaa/PyMoDAQ

## In flight
- T-pymodaq_utils-020 Reconcile on load, part 2: snapshot, new defaults, migrations — approved — owner, 2026-12-05

## Open findings (go to the next /optimize-plan of their scope)
- [agents] A merge run that ends blocked before decide/gate cannot be closed (merge.py close: 'nothing decided yet'), so it gets no ledger line: both M12 runs on
- [agents] task.py checks waited ~20 min per attempt on a hung pytest (2% CPU) and the agent retried 3 times (~60 min) without a stack dump; add per-test timeout
- [agents] No notion of known-flaky tests: a flaky pyqt6 test (state_manager_test, 3 of 5 plain dev_agent runs) and the random pyside6 abort block merges as CI r
- [agents] findings.py add only accepts ci-upstream/review/run/plugin, and /optimize-research does not file its proposed tasks as findings, so research notes nev
- [pymodaq_utils] task.py start (port-on-conflict path) writes registry.py on dev_agent then switches to the new branch with registry.jsonl uncommitted; checks refuses 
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
- [pymodaq_utils] pytest --cov=pymodaq_utils.config fails at collection (numpy 'cannot load module more than once'), base commit too
- [pymodaq_utils] System-config-dir fallback (config.py:114-121) now uncovered; was only hit because /etc is unwritable and it wrote into real HOME; needs a machine-ind
- [pymodaq_data] Test suites of pymodaq_data/gui/pymodaq still use the real ~/.pymodaq (pymodaq_utils fixed by T-018)
- [pymodaq_utils] PermissionError fallback (config.py:114-121) has no deterministic test now that the suite no longer hits /etc
- [pymodaq_utils] pymodaq_data/gui/pymodaq suites still write to the real ~/.pymodaq (unverified, from specialist report)
- [agents] task.py start accepts an approved task whose 'depends on' PR is not merged (T-pymodaq_utils-019 vs open PR #44); only the coordinator's reading enforc
- [pymodaq_scripting] Same lost-update pattern on _settings_future (utils.py:162-163), _snap_data_future (~267/296-297) and Dashboard futures (365-396); protocol has no req
- [pymodaq_scripting] Without pymodaq imported, decoding a DataActuator position raises ValueError (Unknown type) instead of giving DataRaw; move future may never complete
- [pymodaq_scripting] docs/automodule.py run twice appends a second :exclude-members: H5Exporter line, breaking the build
- [pymodaq_scripting] pymodaq_scripting/examples/*.py connect to LECO at import; autodoc or test collection importing them hangs
- [pymodaq_scripting] scan example never imports pymodaq, so per findings.jsonl:78 the DataActuator reply may fail to decode and `move_abs(...).result()` hang (unverified e
- [pymodaq_scripting] tests-scripting.yml 'Install the libraries Qt needs' fails: apt 404 on libegl-mesa0 (stale package index, no apt-get update / --fix-missing)
- [pymodaq_utils] get_set_path mkdir() lacks parents=True: PYMODAQ_CONFIG_DIR pointing to a missing folder makes import fail with FileNotFoundError
- [pymodaq_utils] External plugins subclassing pymodaq_utils Config (not BaseConfig) inherit _reconcile_on_load=True; none in repo, external plugins unverified
- [pymodaq] test_load[Sequencer] failed once under pyside6, passed on rerun (flaky)
- [pymodaq_utils] external plugins subclassing pymodaq_utils Config would be reconciled on load, unverified whether any exist

## Recent runs
| run | command | outcome | min | out tok | note |
|---|---|---|---|---|---|
| 2026-12-05-merge-T-pymodaq_data-004-r1 | optimize-merge | ok | 5.8 | 7450 | T-pymodaq_data-004: done — PR #47 open, awaiting the human: registry r |
| 2026-12-05-run-T-pymodaq_data-005 | optimize-run | ok | 2.3 | 6536 | ureg + H5Backend restored as plain imports; identity test; 705 passed  |
| 2026-12-05-merge-T-pymodaq_data-005-r1 | optimize-merge | ok | 4.9 | 5924 | T-pymodaq_data-005: done — PR #48 open, awaiting the human: reviewer:  |
| 2026-12-05-plan-pymodaq_scripting | optimize-plan | ok | 4.0 | 70616 |  |
| 2026-12-05-run-T-pymodaq_scripting-003 | optimize-run | ok | 16.2 | 16824 | docs wiring + guide fixes; DataRaw note omitted (specialist found deco |
| 2026-12-05-merge-T-pymodaq_scripting-003-r1 | optimize-merge | ok | 8.3 | 10163 | T-pymodaq_scripting-003: blocked — PR CI red: NEW-FAILURE pymodaq_scri |
| 2026-12-05-run-T-pymodaq_utils-019 | optimize-run | ok | 26.3 | 33208 | reconcile-on-load part 1, 281 lines, opt-in on core configs; gui pre-e |
| 2026-12-05-merge-T-pymodaq_utils-019-r1 | optimize-merge | ok | 15.3 | 15866 | T-pymodaq_utils-019: done — PR #50 open, awaiting the human: registry  |
| 2026-12-05-run-T-pymodaq_scripting-004 | optimize-run | ok | 1.1 | 5100 | _ask_move helper; move_abs/move_rel delegate; example dead var removed |
| 2026-12-05-merge-T-pymodaq_scripting-004-r1 | optimize-merge | ok | 7.6 | 6096 | T-pymodaq_scripting-004: blocked — PR CI red: NEW-FAILURE pymodaq_scri |

## Done so far
- tasks done: 51; PRs merged into dev_agent: 41
