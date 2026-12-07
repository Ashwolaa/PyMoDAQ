# Consortium status — generated 2026-12-08 00:05 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `b962e2844`; 777 commits ahead of upstream/dev (113 files changed, 2112 insertions(+), 384 deletions(-))
- today: runs 0/20, specialist_runs 0/10, prs_opened 0/6, reviews 0/10; outcomes: none
- last /usage reading: 2026-12-07T21:53:29.427000+00:00  session 11% (resets Dec 7, 11:20pm (Europe/Paris))  week 20% (resets Dec 13, 12am (Europe/Paris))
- next cycle step: `idle`

## Needs you
- approve or drop **T-tool-C01** ci.py: classify red jobs vs dev_agent base (KNOWN-BASE) — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C02** merge.py: show veto reason and hard-rule at top of wait message — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C03** /optimize-plan: give advisors prior triage "Dropped" lists — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C04** merge_gate.py: auto-merge test-only PRs approved by decider-test-change — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C05** ledger.py reject duplicate run ids; task.py add task id to branch name — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C06** triage: route tool tasks to a tool command, not /optimize-run — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C07** ledger: add window-share field — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C08** Restrict advisor-performance to UI scopes (committee recommendation; human confirms) — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-pymodaq_utils-029** Remove the assertion-free config_test.py::test_import — proposed — from the T-028 audit, awaiting decider-test-change and the owner (`.agents/plans/2026-12-07-pymodaq_utils.md`)
- approve or drop **T-pymodaq_utils-030** Make the two slow pymodaq_utils tests fast without weakening them — proposed — from the T-028 audit, awaiting decider-test-change and the owner (`.agents/plans/2026-12-07-pymodaq_utils.md`)
- approve or drop **T-pymodaq_utils-031** Tests for the 0%-covered modules (serialize and plugin_testing) — proposed — from the T-028 audit, awaiting the owner (`.agents/plans/2026-12-07-pymodaq_utils.md`)
- grill pending: **pymodaq-managers-entrypoint** (pymodaq) — answer with `/optimize-grill pymodaq-managers-entrypoint`
- grill pending: **monaco-run-concurrency** (pymodaq_gui) — answer with `/optimize-grill monaco-run-concurrency`
- blocked: **T-pymodaq-002** — blocked — vetoed by both: qtpy has no PyQt6 QtStateMachine; owner to confirm states.py as a hard-rule-6 exception
- blocked: **T-pymodaq-006** — blocked — vetoed by both: not status colours; re-triage as a ThemeColor task if wanted
- blocked: **T-pymodaq-008** — blocked — vetoed by decider-test-change: fix as written weakens asserts; re-scope as root-cause task
- blocked: **T-pymodaq-016** — blocked — test-change veto on missing evidence; needs a reproduction + root cause (see notes), then re-triage
- blocked: **T-pymodaq_utils-026** — blocked — both decisioners veto as scoped; needs the human or a re-scoped task

## In flight
- nothing queued

## Open findings (go to the next /optimize-plan of their scope)
- [agents] A merge run that ends blocked before decide/gate cannot be closed (merge.py close: 'nothing decided yet'), so it gets no ledger line: both M12 runs on
- [agents] task.py checks waited ~20 min per attempt on a hung pytest (2% CPU) and the agent retried 3 times (~60 min) without a stack dump; add per-test timeout
- [agents] No notion of known-flaky tests: a flaky pyqt6 test (state_manager_test, 3 of 5 plain dev_agent runs) and the random pyside6 abort block merges as CI r
- [agents] findings.py add only accepts ci-upstream/review/run/plugin, and /optimize-research does not file its proposed tasks as findings, so research notes nev
- [pymodaq_utils] task.py start (port-on-conflict path) writes registry.py on dev_agent then switches to the new branch with registry.jsonl uncommitted; checks refuses 
- [agents] task.py keeps only the last 400 chars of a crashed pytest run: the faulthandler stack is lost, and a pre-existing crash is never compared with the bas
- [pymodaq_data] hyperspy exporter crashes: data.data is a list, .reshape at hyperspy.py:57 and axes.items() at :64 raise
- [pymodaq_data] Test suites of pymodaq_data/gui/pymodaq still use the real ~/.pymodaq (pymodaq_utils fixed by T-018)
- [pymodaq_utils] pymodaq_data/gui/pymodaq suites still write to the real ~/.pymodaq (unverified, from specialist report)
- [agents] task.py start accepts an approved task whose 'depends on' PR is not merged (T-pymodaq_utils-019 vs open PR #44); only the coordinator's reading enforc
- [pymodaq_scripting] Same lost-update pattern on _settings_future (utils.py:162-163), _snap_data_future (~267/296-297) and Dashboard futures (365-396); protocol has no req
- [pymodaq_scripting] Without pymodaq imported, decoding a DataActuator position raises ValueError (Unknown type) instead of giving DataRaw; move future may never complete
- [pymodaq_scripting] docs/automodule.py run twice appends a second :exclude-members: H5Exporter line, breaking the build
- [pymodaq_scripting] pymodaq_scripting/examples/*.py connect to LECO at import; autodoc or test collection importing them hangs
- [pymodaq_scripting] scan example never imports pymodaq, so per findings.jsonl:78 the DataActuator reply may fail to decode and `move_abs(...).result()` hang (unverified e
- [pymodaq_utils] load() still writes outside PYMODAQ_CONFIG_DIR under pytest (check_config missing keys, system/user file creation); predates T-020
- [pymodaq_utils] pymodaq/gui/data conftests may not set PYMODAQ_CONFIG_DIR (unverified): each core-config load would log 'Not reconciling' under pytest after T-020
- [pymodaq_utils] specialist prompt asks for merge_gate.py lint before committing, but lint needs --branch and checks committed changes only
- [pymodaq_gui] roi.py still has unused TYPE_CHECKING, List (:3) and plot_utils (:26) imports (flake8 F401; plot_utils re-import by others unverified)
- [pymodaq_gui] filter.py:7 imports List, Tuple unused (flake8 F401)
- [pymodaq] DataToExport.__init__ still has `data: List[DataWithAxes] = []` (line 3651); harmless today since it copies via the setter, unverified
- [pymodaq_gui] `vLayout.addwidget(label2D)` should be `addWidget` (AttributeError when a node has pixmap2D; reachability unverified)
- [pymodaq] commented-out `_running_led.setToolTip('logging status: ...')` copy-pasted from the logger in the sequencer (dead comment, unverified relevance)
- [pymodaq] with test_crash_isolation (-p xdist -n 1, max-worker-restart) a worker crash is usually reported as a FAILED test id, so this branch may rarely fire a
- [pymodaq_utils] is_dir() then mkdir() without exist_ok: a concurrent creator or an existing file of that name raises FileExistsError (pre-existing, not exercised, unv

## Recent runs
| run | command | outcome | min | out tok | note |
|---|---|---|---|---|---|
| 2026-12-07-run-T-pymodaq_utils-025 | optimize-run | ok | 1.5 | 6744 | docs page config_versioning.rst; docs-only, no package tests |
| 2026-12-07-merge-T-pymodaq_utils-025-r1 | optimize-merge | ok | 2.4 | 10100 | T-pymodaq_utils-025: blocked — review: Adds a developer page on versio |
| 2026-12-07-run-T-pymodaq_utils-025-r1 | optimize-run | ok | 1.7 | 3424 | rework r1: two wording fixes in config_versioning.rst |
| 2026-12-07-merge-T-pymodaq_utils-025-r2 | optimize-merge | ok | 6.0 | 5799 | T-pymodaq_utils-025: done — PR #66 open, awaiting the human: a decider |
| 2026-12-07-run-T-pymodaq_utils-027 | optimize-run | ok | 2.1 | 4458 | docstring order fixed to match _migrate/load |
| 2026-12-07-merge-T-pymodaq_utils-027-r1 | optimize-merge | ok | 1.5 | 6927 | T-pymodaq_utils-027: blocked — review: Docstrings of BaseConfig, _reco |
| 2026-12-07-run-T-pymodaq_utils-028 | optimize-run | ok | 3.8 | 6098 | done — audit report .agents/reports/pymodaq_utils/2026-12-07-test-audi |
| T-pymodaq_utils-027-stop | optimize-run | budget | 0.2 | 1436 | budget STOP runs 20>=20; T-027 rework not started |
| 2026-12-07-run-T-pymodaq_utils-027-r1 | optimize-run | ok | 11.6 | 4774 | r1 rework: 3 docstring findings fixed |
| 2026-12-07-merge-T-pymodaq_utils-027-r2 | optimize-merge | ok | 6.0 | 5360 | T-pymodaq_utils-027: done — PR #67 open, awaiting the human: plan show |

## Done so far
- tasks done: 70; PRs merged into dev_agent: 64
