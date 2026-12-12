# Consortium status — generated 2026-12-12 23:37 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `34cf4067b`; 971 commits ahead of upstream/dev (125 files changed, 2752 insertions(+), 481 deletions(-))
- today: runs 3/20, specialist_runs 1/10, prs_opened 0/6, reviews 1/10; outcomes: ok 3
- last /usage reading: 2026-12-10T10:35:13.334000+00:00  session 71% (resets Dec 10, 12pm (Europe/Paris))  week 48% (resets Dec 13, 12am (Europe/Paris))
- next cycle step: `run T-pymodaq_data-024 .agents/plans/2026-12-12-pymodaq_data.md`

## Needs you
- approve or drop **T-tool-C01** ci.py: classify red jobs vs dev_agent base (KNOWN-BASE) — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C02** merge.py: show veto reason and hard-rule at top of wait message — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C03** /optimize-plan: give advisors prior triage "Dropped" lists — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C04** merge_gate.py: auto-merge test-only PRs approved by decider-test-change — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C05** ledger.py reject duplicate run ids; task.py add task id to branch name — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C06** triage: route tool tasks to a tool command, not /optimize-run — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C07** ledger: add window-share field — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-tool-C08** Restrict advisor-performance to UI scopes (committee recommendation; human confirms) — proposed (`.agents/plans/2026-12-06-committee.md`)
- approve or drop **T-pymodaq_data-017** FileCopier.copy: per-destination lock — proposed (`.agents/plans/2026-12-08-pymodaq_data-r2.md`)
- grill pending: **pymodaq-managers-entrypoint** (pymodaq) — answer with `/optimize-grill pymodaq-managers-entrypoint`
- grill pending: **monaco-run-concurrency** (pymodaq_gui) — answer with `/optimize-grill monaco-run-concurrency`
- **T-pymodaq_data-019** — done — PR #84 open, awaiting the human: registry risk is medium; plan risk is medium; a decider vetoed or blocked it in the plan; plan shows 1 approving decider(s), 2 needed; reviewer: public_api yes;
- blocked: **T-pymodaq-002** — blocked — vetoed by both: qtpy has no PyQt6 QtStateMachine; owner to confirm states.py as a hard-rule-6 exception
- blocked: **T-pymodaq-006** — blocked — vetoed by both: not status colours; re-triage as a ThemeColor task if wanted
- blocked: **T-pymodaq-008** — blocked — vetoed by decider-test-change: fix as written weakens asserts; re-scope as root-cause task
- blocked: **T-pymodaq-016** — blocked — test-change veto on missing evidence; needs a reproduction + root cause (see notes), then re-triage
- blocked: **T-pymodaq_data-023** — blocked — review: ArgStdProcessor now keeps the input data distribution (spread in, spread out, like argmax/argmin/argmean) and the argmax/argmean/argstd docstrings are corrected

## In flight
- T-pymodaq_data-023 argstd keeps distribution; fix processor docstrings — blocked — review: ArgStdProcessor now keeps the input data distribution (spread in, spread out, like argmax/argmin/argmean) and the argmax/argmean/argstd docstrings are corrected
- T-pymodaq_data-024 add_array: clear error for unresolved 'as_is'; pin bool NaN fill — approved — owner, 2026-12-12
- T-pymodaq_data-025 Axes manager: index == ndim is out of range — approved — owner, 2026-12-12

## Open findings (go to the next /optimize-plan of their scope)
- [agents] A merge run that ends blocked before decide/gate cannot be closed (merge.py close: 'nothing decided yet'), so it gets no ledger line: both M12 runs on
- [agents] task.py checks waited ~20 min per attempt on a hung pytest (2% CPU) and the agent retried 3 times (~60 min) without a stack dump; add per-test timeout
- [agents] No notion of known-flaky tests: a flaky pyqt6 test (state_manager_test, 3 of 5 plain dev_agent runs) and the random pyside6 abort block merges as CI r
- [agents] findings.py add only accepts ci-upstream/review/run/plugin, and /optimize-research does not file its proposed tasks as findings, so research notes nev
- [pymodaq_utils] task.py start (port-on-conflict path) writes registry.py on dev_agent then switches to the new branch with registry.jsonl uncommitted; checks refuses 
- [agents] task.py keeps only the last 400 chars of a crashed pytest run: the faulthandler stack is lost, and a pre-existing crash is never compared with the bas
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
- [pymodaq_utils] pip freeze takes 7-11 s on WSL; a product-side faster path (importlib.metadata) would speed test_freeze and first pymodaq import
- [pymodaq_utils] real pip freeze costs 7-11 s wall time per call (test_freeze and every first pymodaq import); a faster product-side listing would be its own task (unv
- [pymodaq_utils] DeSerializer.bytes_deserialization unpacks 2 values from get_apply_deserializer, which returns one: ValueError
- [pymodaq_utils] Socket.check_receiving never returns data it reads, runs split_nbytes on its argument; no caller found
- [pymodaq_gui] PyQt6 segfault in theming_test test_viewer2d_histograms_follow (unverified vs base)

## Recent runs
| run | command | outcome | min | out tok | note |
|---|---|---|---|---|---|
| 2026-12-10-merge-T-pymodaq_data-019-r1 | optimize-merge | ok | 2.5 | 9496 | T-pymodaq_data-019: blocked — review: PlotColors.check_color now raise |
| 2026-12-10-run-T-pymodaq_data-020 | optimize-run | ok | 3.0 | 6422 | int add_array: non-finite fill -> 0, 2 tests, both Qt bindings green |
| 2026-12-10-merge-T-pymodaq_data-020-r1 | optimize-merge | ok | 6.3 | 6746 | T-pymodaq_data-020: done — PR #82 open, awaiting the human: registry r |
| 2026-12-10-run-T-pymodaq_data-021 | optimize-run | ok | 3.1 | 6958 | argmean/argstd nav axis fixed; test added, coverage 93->94% |
| 2026-12-10-merge-T-pymodaq_data-021-r1 | optimize-merge | ok | 6.5 | 7768 | T-pymodaq_data-021: done — PR #83 open, awaiting the human: registry r |
| 2026-12-10-run-T-pymodaq_data-019-r1 | optimize-run | ok | 2.6 | 4471 | rework r1: check_color no longer consumes one-shot iterators |
| 2026-12-10-merge-T-pymodaq_data-019-r2 | optimize-merge | ok | 6.2 | 7656 | T-pymodaq_data-019: done — PR #84 open, awaiting the human: registry r |
| plan-pymodaq_data-2026-12-12 | optimize-plan | ok | 4.7 | 80431 |  |
| 2026-12-12-run-T-pymodaq_data-023 | optimize-run | ok | 2.7 | 7184 | argstd keeps distribution; docstrings fixed |
| 2026-12-12-merge-T-pymodaq_data-023-r1 | optimize-merge | ok | 1.3 | 5162 | T-pymodaq_data-023: blocked — review: ArgStdProcessor now keeps the in |

## Done so far
- tasks done: 88; PRs merged into dev_agent: 80
