# Consortium status — generated 2026-12-06 19:48 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `e30346a28`; 603 commits ahead of upstream/dev (99 files changed, 1534 insertions(+), 351 deletions(-))
- today: runs 10/20, specialist_runs 4/10, prs_opened 3/6, reviews 4/10; outcomes: ok 10
- last /usage reading: 2026-12-06T18:47:01.493000+00:00  session 41% (resets Dec 6, 9:50pm (Europe/Paris))  week 4% (resets Dec 13, 12am (Europe/Paris))
- next cycle step: `run T-pymodaq-012 .agents/plans/2026-12-06-pymodaq.md`

## Needs you
- approve or drop **T-pymodaq_gui-006** Remove the return-in-finally in ViewerND and the bare except in add_widget — proposed (`.agents/plans/2026-12-05-pymodaq_gui.md`)
- approve or drop **T-pymodaq_gui-009** MultistateLED default colours through StatusPalette — proposed (`.agents/plans/2026-12-05-pymodaq_gui.md`)
- approve or drop **T-pymodaq_scripting-005** Fix lost-update race on `_move_done_future` / `_send_position_future` — proposed (`.agents/plans/2026-12-05-pymodaq_scripting.md`)
- approve or drop **T-tool-C01** ci.py: classify red jobs vs dev_agent base (KNOWN-BASE) — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C02** merge.py: show veto reason and hard-rule at top of wait message — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C03** /optimize-plan: give advisors prior triage "Dropped" lists — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C04** merge_gate.py: auto-merge test-only PRs approved by decider-test-change — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C05** ledger.py reject duplicate run ids; task.py add task id to branch name — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C06** triage: route tool tasks to a tool command, not /optimize-run — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C07** ledger: add window-share field — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C08** Restrict advisor-performance to UI scopes (committee recommendation; human confirms) — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-pymodaq-013** Fix tooltip typos and language — proposed (UI scope) (`.agents/plans/2026-12-06-pymodaq.md`)
- approve or drop **T-pymodaq-014** Feedback when the scripting action cannot act — proposed (UI scope) (`.agents/plans/2026-12-06-pymodaq.md`)
- approve or drop **T-pymodaq-017** Keep the 'Fatal Python error' block of a crashed check — proposed (guard script) (`.agents/plans/2026-12-06-pymodaq.md`)
- grill pending: **pymodaq-managers-entrypoint** (pymodaq) — answer with `/optimize-grill pymodaq-managers-entrypoint`
- grill pending: **monaco-run-concurrency** (pymodaq_gui) — answer with `/optimize-grill monaco-run-concurrency`
- blocked: **T-pymodaq-002** — blocked — vetoed by both: qtpy has no PyQt6 QtStateMachine; owner to confirm states.py as a hard-rule-6 exception
- blocked: **T-pymodaq-006** — blocked — vetoed by both: not status colours; re-triage as a ThemeColor task if wanted
- blocked: **T-pymodaq-008** — blocked — vetoed by decider-test-change: fix as written weakens asserts; re-scope as root-cause task
- blocked: **T-pymodaq_gui-008** — blocked — both decisioners veto the skip as written; owner to accept the reworded task above
- blocked: **T-pymodaq-012** — blocked — review: PR #54 mypy fails (CI run 47676361708): pymodaq/utils/data.py:125 param defaulting to None is still typed list[DataWithAxes]; annotate Optional and check the other four sites against mypy (run mypy as typing.yml does) before finishing
- blocked: **T-pymodaq-015** — blocked — PR CI unavailable: flaky pyside6 extension_loading_test (Logger), attempt 2 of the run passed 2026-12-06; retry the merge
- blocked: **T-pymodaq-016** — blocked — test-change veto on missing evidence; needs a reproduction + root cause (see notes), then re-triage

## In flight
- T-pymodaq-012 None sentinel for mutable default arguments — blocked — review: PR #54 mypy fails (CI run 47676361708): pymodaq/utils/data.py:125 param defaulting to None is still typed list[DataWithAxes]; annotate Optional and check the other four sites against mypy (run mypy as typing.yml does) before finishing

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

## Recent runs
| run | command | outcome | min | out tok | note |
|---|---|---|---|---|---|
| 2026-12-06-run-T-pymodaq_gui-007 | optimize-run | ok | 5.9 | 5898 | 3 files, unused imports + W605; flake8/layering/lint ok; pyqt6+pyside6 |
| 2026-12-06-merge-T-pymodaq_gui-007-r1 | optimize-merge | ok | 2.0 | 8596 | T-pymodaq_gui-007: blocked — review: Removes unused imports from roi.p |
| 2026-12-06-run-T-pymodaq_gui-007-r1 | optimize-run | ok | 4.5 | 2853 | rework: removed time and OrderedDict unused imports per review r1; pre |
| 2026-12-06-merge-T-pymodaq_gui-007-r2 | optimize-merge | ok | 12.9 | 5484 | T-pymodaq_gui-007: done — PR #53 open, awaiting the human: touches a U |
| 2026-12-06-plan-pymodaq | optimize-plan | ok | 5.0 | 70744 |  |
| 2026-12-06-run-T-pymodaq-012 | optimize-run | ok | 23.0 | 6578 | None sentinels, 4 files; pyqt6+pyside6 942 passed |
| 2026-12-06-merge-T-pymodaq-012-r1 | optimize-merge | ok | 15.1 | 6689 | T-pymodaq-012: blocked — PR CI red: NEW-FAILURE repo / mypy / exit 1 / |
| 2026-12-06-run-T-pymodaq-015 | optimize-run | ok | 18.1 | 3261 | one-line Changelog URL fix; checks green on pyqt6+pyside6 |
| 2026-12-06-merge-T-pymodaq-015-r1 | optimize-merge | ok | 23.4 | 3845 | T-pymodaq-015: blocked — PR CI red: NEW-FAILURE pymodaq / tests (ubunt |
| 2026-12-06-review | optimize-review | ok | 3.2 | 16923 | committee review |

## Done so far
- tasks done: 55; PRs merged into dev_agent: 50
