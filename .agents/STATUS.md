# Consortium status — generated 2026-12-06 23:22 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `8106a4ed2`; 660 commits ahead of upstream/dev (106 files changed, 1666 insertions(+), 372 deletions(-))
- today: runs 27/40, specialist_runs 12/20, prs_opened 8/12, reviews 13/20; outcomes: ok 26, failed 1
- last /usage reading: 2026-12-06T22:16:35.457000+00:00  session 22% (resets Dec 7, 2:50am (Europe/Paris))  week 8% (resets Dec 13, 12am (Europe/Paris))
- next cycle step: `run T-pymodaq_gui-009 .agents/plans/2026-12-05-pymodaq_gui.md`

## Needs you
- approve or drop **T-tool-C01** ci.py: classify red jobs vs dev_agent base (KNOWN-BASE) — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C02** merge.py: show veto reason and hard-rule at top of wait message — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C03** /optimize-plan: give advisors prior triage "Dropped" lists — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C04** merge_gate.py: auto-merge test-only PRs approved by decider-test-change — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C05** ledger.py reject duplicate run ids; task.py add task id to branch name — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C06** triage: route tool tasks to a tool command, not /optimize-run — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C07** ledger: add window-share field — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C08** Restrict advisor-performance to UI scopes (committee recommendation; human confirms) — proposed (`.agents/plans/2026-12-06-committee.md`)
- grill pending: **pymodaq-managers-entrypoint** (pymodaq) — answer with `/optimize-grill pymodaq-managers-entrypoint`
- grill pending: **monaco-run-concurrency** (pymodaq_gui) — answer with `/optimize-grill monaco-run-concurrency`
- **T-pymodaq-013** — done — PR #59 open, awaiting the human: touches a UI scope: packages/pymodaq/src/pymodaq/extensions/daq_logger/daq_logger_legacy.py, packages/pymodaq/src/pymodaq/utils/chrono_timer.py
- **T-pymodaq-017** — done — PR #60 open, awaiting the human: tool branch changes the agents' guards: .agents/scripts/task.py
- blocked: **T-pymodaq-002** — blocked — vetoed by both: qtpy has no PyQt6 QtStateMachine; owner to confirm states.py as a hard-rule-6 exception
- blocked: **T-pymodaq-006** — blocked — vetoed by both: not status colours; re-triage as a ThemeColor task if wanted
- blocked: **T-pymodaq-008** — blocked — vetoed by decider-test-change: fix as written weakens asserts; re-scope as root-cause task
- blocked: **T-pymodaq_gui-009** — blocked — review: MultistateLED and the LED parameters now take their default red/green from StatusPalette (CRITICAL/IDLE) so they follow the theme, keeping DEFAULT_STATES as the
- blocked: **T-pymodaq-014** — blocked — review: Warns and unticks the "Enable scripting" action when the application cannot be controlled through LECO, and rewords the "Run Leco Coordinator" tooltip.
- blocked: **T-pymodaq-016** — blocked — test-change veto on missing evidence; needs a reproduction + root cause (see notes), then re-triage

## In flight
- T-pymodaq_gui-009 MultistateLED default colours through StatusPalette — blocked — review: MultistateLED and the LED parameters now take their default red/green from StatusPalette (CRITICAL/IDLE) so they follow the theme, keeping DEFAULT_STATES as the
- T-pymodaq-014 Feedback when the scripting action cannot act — blocked — review: Warns and unticks the "Enable scripting" action when the application cannot be controlled through LECO, and rewords the "Run Leco Coordinator" tooltip.

## Open findings (go to the next /optimize-plan of their scope)
- [agents] A merge run that ends blocked before decide/gate cannot be closed (merge.py close: 'nothing decided yet'), so it gets no ledger line: both M12 runs on
- [agents] task.py checks waited ~20 min per attempt on a hung pytest (2% CPU) and the agent retried 3 times (~60 min) without a stack dump; add per-test timeout
- [agents] No notion of known-flaky tests: a flaky pyqt6 test (state_manager_test, 3 of 5 plain dev_agent runs) and the random pyside6 abort block merges as CI r
- [agents] findings.py add only accepts ci-upstream/review/run/plugin, and /optimize-research does not file its proposed tasks as findings, so research notes nev
- [pymodaq_utils] task.py start (port-on-conflict path) writes registry.py on dev_agent then switches to the new branch with registry.jsonl uncommitted; checks refuses 
- [agents] task.py keeps only the last 400 chars of a crashed pytest run: the faulthandler stack is lost, and a pre-existing crash is never compared with the bas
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
- [pymodaq_utils] get_set_path mkdir() lacks parents=True: PYMODAQ_CONFIG_DIR pointing to a missing folder makes import fail with FileNotFoundError
- [pymodaq_utils] External plugins subclassing pymodaq_utils Config (not BaseConfig) inherit _reconcile_on_load=True; none in repo, external plugins unverified
- [pymodaq_utils] external plugins subclassing pymodaq_utils Config would be reconciled on load, unverified whether any exist
- [pymodaq_utils] load() still writes outside PYMODAQ_CONFIG_DIR under pytest (check_config missing keys, system/user file creation); predates T-020
- [pymodaq_utils] pymodaq/gui/data conftests may not set PYMODAQ_CONFIG_DIR (unverified): each core-config load would log 'Not reconciling' under pytest after T-020
- [pymodaq_utils] T-020 split: config_schema_version + migrations + plugin opt-in, and the plugin-template versioning docs page, not on the T-020 branch; need follow-up
- [pymodaq_utils] specialist prompt asks for merge_gate.py lint before committing, but lint needs --branch and checks committed changes only
- [pymodaq_gui] roi.py still has unused TYPE_CHECKING, List (:3) and plot_utils (:26) imports (flake8 F401; plot_utils re-import by others unverified)
- [pymodaq_gui] filter.py:7 imports List, Tuple unused (flake8 F401)
- [pymodaq] DataToExport.__init__ still has `data: List[DataWithAxes] = []` (line 3651); harmless today since it copies via the setter, unverified
- [pymodaq] task.py start gives rework=0 (run id -r0) when a task is blocked-review by a PR CI failure after an approving review; finish then calls registry add a
- [pymodaq_gui] `vLayout.addwidget(label2D)` should be `addWidget` (AttributeError when a node has pixmap2D; reachability unverified)
- [pymodaq] commented-out `_running_led.setToolTip('logging status: ...')` copy-pasted from the logger in the sequencer (dead comment, unverified relevance)
- [pymodaq] with test_crash_isolation (-p xdist -n 1, max-worker-restart) a worker crash is usually reported as a FAILED test id, so this branch may rarely fire a

## Recent runs
| run | command | outcome | min | out tok | note |
|---|---|---|---|---|---|
| 2026-12-06-run-T-pymodaq_gui-008 | optimize-run | ok | 6.5 | 8987 | test_icon_qt: env-only (no icon theme offscreen), runtime xfail; pre-e |
| 2026-12-06-merge-T-pymodaq_gui-008-r1 | optimize-merge | ok | 7.2 | 5499 | T-pymodaq_gui-008: done — PR #58 open, awaiting the human: registry ri |
| 2026-12-06-run-T-pymodaq_gui-009 | optimize-run | ok | 6.7 | 8161 | MultistateLED defaults via StatusPalette; default_states() helper adde |
| 2026-12-06-merge-T-pymodaq_gui-009-r1 | optimize-merge | ok | 2.5 | 9566 | T-pymodaq_gui-009: blocked — review: MultistateLED and the LED paramet |
| 2026-12-06-run-T-pymodaq-013 | optimize-run | ok | 15.0 | 3123 | tooltip typos: chrono_timer, daq_logger_legacy; ramping unchanged |
| 2026-12-06-merge-T-pymodaq-013-r1 | optimize-merge | ok | 12.2 | 4287 | T-pymodaq-013: done — PR #59 open, awaiting the human: touches a UI sc |
| 2026-12-06-run-T-pymodaq-014 | optimize-run | ok | 19.0 | 4587 | scripting action: warn + untick when app is not LECO; tooltip reworded |
| 2026-12-06-merge-T-pymodaq-014-r1 | optimize-merge | ok | 1.8 | 7557 | T-pymodaq-014: blocked — review: Warns and unticks the "Enable scripti |
| 2026-12-06-run-T-pymodaq-017 | optimize-run | ok | 2.0 | 4813 | keeps the Fatal Python error block of a crashed check |
| 2026-12-06-merge-T-pymodaq-017-r1 | optimize-merge | ok | 5.6 | 4556 | T-pymodaq-017: done — PR #60 open, awaiting the human: tool branch cha |

## Done so far
- tasks done: 62; PRs merged into dev_agent: 55
