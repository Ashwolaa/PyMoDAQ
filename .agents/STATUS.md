# Consortium status — generated 2026-12-07 09:54 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `6213efc0b`; 722 commits ahead of upstream/dev (111 files changed, 1824 insertions(+), 384 deletions(-))
- today: runs 11/20, specialist_runs 5/10, prs_opened 3/6, reviews 5/10; outcomes: ok 11
- last /usage reading: 2026-12-07T07:18:31.530000+00:00  session 53% (resets Dec 7, 12pm (Europe/Paris))  week 14% (resets Dec 13, 12am (Europe/Paris))
- next cycle step: `run T-pymodaq_utils-024 .agents/plans/2026-12-07-pymodaq_utils.md`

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
- blocked: **T-pymodaq-002** — blocked — vetoed by both: qtpy has no PyQt6 QtStateMachine; owner to confirm states.py as a hard-rule-6 exception
- blocked: **T-pymodaq-006** — blocked — vetoed by both: not status colours; re-triage as a ThemeColor task if wanted
- blocked: **T-pymodaq-008** — blocked — vetoed by decider-test-change: fix as written weakens asserts; re-scope as root-cause task
- blocked: **T-pymodaq-016** — blocked — test-change veto on missing evidence; needs a reproduction + root cause (see notes), then re-triage
- blocked: **T-pymodaq_utils-024** — blocked — review: owner granted one more round (extra_rounds: 1) for the 4 r2 findings: config.py:622 loop over files not results (+test), docstrings 429-430, 553-554, 579, config_schema_test.py:331 over 120 chars
- blocked: **T-pymodaq_utils-025** — blocked — waiting on T-pymodaq_utils-024 (re-propose after it merges)
- blocked: **T-pymodaq_utils-026** — blocked — both decisioners veto as scoped; needs the human or a re-scoped task

## In flight
- T-pymodaq_utils-024 config_schema_version + migrations + plugin opt-in — blocked — review: owner granted one more round (extra_rounds: 1) for the 4 r2 findings: config.py:622 loop over files not results (+test), docstrings 429-430, 553-554, 579, config_schema_test.py:331 over 120 chars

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
| 2026-12-07-merge-T-pymodaq-014-r2 | optimize-merge | ok | 18.3 | 6192 | T-pymodaq-014: done — PR #62 open, awaiting the human: touches tests:  |
| 2026-12-07-plan-pymodaq_utils | optimize-plan | ok | 3.7 | 69043 |  |
| 2026-12-07-run-T-pymodaq_utils-022 | optimize-run | ok | 1.6 | 4376 | get_set_path parents=True + 4 tests |
| 2026-12-07-merge-T-pymodaq_utils-022-r1 | optimize-merge | ok | 5.1 | 6364 | T-pymodaq_utils-022: done — PR #63 open, awaiting the human: touches t |
| 2026-12-07-run-T-pymodaq_utils-023 | optimize-run | ok | 2.3 | 6017 | reconcile only for classes setting the flag in own body |
| 2026-12-07-merge-T-pymodaq_utils-023-r1 | optimize-merge | ok | 5.7 | 6710 | T-pymodaq_utils-023: done — PR #64 open, awaiting the human: registry  |
| 2026-12-07-run-T-pymodaq_utils-024 | optimize-run | ok | 3.8 | 14757 | config_schema_version + config_migrations opt-in, 117 lines |
| 2026-12-07-merge-T-pymodaq_utils-024-r1 | optimize-merge | ok | 2.4 | 13394 | T-pymodaq_utils-024: blocked — review: Adds an opt-in `config_schema_v |
| 2026-12-07-run-T-pymodaq_utils-024-r1 | optimize-run | ok | 3.4 | 13724 | rework r1: 4 review findings fixed |
| 2026-12-07-merge-T-pymodaq_utils-024-r2 | optimize-merge | ok | 2.6 | 13112 | T-pymodaq_utils-024: blocked — review: Adds an opt-in `config_schema_v |

## Done so far
- tasks done: 66; PRs merged into dev_agent: 61
