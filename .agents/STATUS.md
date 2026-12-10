# Consortium status — generated 2026-12-10 10:57 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `122dc5c89`; 945 commits ahead of upstream/dev (125 files changed, 2680 insertions(+), 473 deletions(-))
- today: runs 12/20, specialist_runs 5/10, prs_opened 4/6, reviews 6/10; outcomes: ok 12
- last /usage reading: 2026-12-10T09:57:02.826000+00:00  session 54% (resets Dec 10, 12pm (Europe/Paris))  week 46% (resets Dec 13, 12am (Europe/Paris))
- next cycle step: `run T-pymodaq_data-021 .agents/plans/2026-12-10-pymodaq_data.md`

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
- **T-pymodaq_data-018** — done — PR #81 open, awaiting the human: touches tests: packages/pymodaq_data/tests/data_test.py
- **T-pymodaq_data-020** — done — PR #82 open, awaiting the human: registry risk is medium; plan risk is medium; touches tests: packages/pymodaq_data/tests/h5module_test/saving_test.py
- blocked: **T-pymodaq-002** — blocked — vetoed by both: qtpy has no PyQt6 QtStateMachine; owner to confirm states.py as a hard-rule-6 exception
- blocked: **T-pymodaq-006** — blocked — vetoed by both: not status colours; re-triage as a ThemeColor task if wanted
- blocked: **T-pymodaq-008** — blocked — vetoed by decider-test-change: fix as written weakens asserts; re-scope as root-cause task
- blocked: **T-pymodaq-016** — blocked — test-change veto on missing evidence; needs a reproduction + root cause (see notes), then re-triage
- blocked: **T-pymodaq_data-019** — blocked — review: PlotColors.check_color now raises an explicit TypeError for non-iterable colours and gives a UserWarning, while still accepting the colour, when a colour does n

## In flight
- T-pymodaq_data-019 PlotColors.check_color: reject a wrong-length colour (warn first) — blocked — review: PlotColors.check_color now raises an explicit TypeError for non-iterable colours and gives a UserWarning, while still accepting the colour, when a colour does n
- T-pymodaq_data-021 argmean/argstd with a navigation axis — approved — owner, 2026-12-10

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
- [pymodaq_data] Session temp config folders (`pymodaq_{data,utils}_tests_config_*`, user/config/*.toml) sometimes stay in /tmp after a run (seen after a full `--cov` 
- [pymodaq_data] get_axis_from_index (data.py:1674) uses `>` like get_shape_from_index; index == ndim returns (False, None) instead of raising; behaviour change, needs
- [pymodaq_data] get_axis_from_index (data.py:1674) uses '>' like get_shape_from_index; behaviour change, needs own task and compat check
- [pymodaq_data] same `index > len(self._data_shape)` off-by-one at data.py:1674: index == ndim is not rejected (harmless today, returns False, None; unverified whethe
- [pymodaq_gui] PyQt6 segfault in theming_test test_viewer2d_histograms_follow (unverified vs base)
- [pymodaq_data] config `dynamic` default 'as_is' would make `np.dtype(array_type)` raise when array_to_save is None and array_type is None (unverified whether reachab

## Recent runs
| run | command | outcome | min | out tok | note |
|---|---|---|---|---|---|
| 2026-12-10-merge-T-pymodaq_data-016-r1 | optimize-merge | ok | 1.9 | 6970 | T-pymodaq_data-016: blocked — review: Replace the `return` in `finally |
| 2026-12-10-run-T-pymodaq_data-016-r1 | optimize-run | ok | 2.3 | 4420 | rework r1: broken-module test now fails on old code (order forced, log |
| 2026-12-10-merge-T-pymodaq_data-016-r2 | optimize-merge | ok | 6.4 | 7197 | T-pymodaq_data-016: done — PR #80 open, awaiting the human: registry r |
| plan-pymodaq_data-2026-12-10 | optimize-plan | ok | 4.5 | 70325 |  |
| 2026-12-10-run-T-pymodaq_data-018 | optimize-run | ok | 2.8 | 5686 | > to >= in both get_shape_from_index, tests added |
| 2026-12-10-merge-T-pymodaq_data-018-r1 | optimize-merge | ok | 6.0 | 6471 | T-pymodaq_data-018: done — PR #81 open, awaiting the human: touches te |
| 2026-12-10-run-T-pymodaq_data-019 | optimize-run | ok | 4.5 | 8264 | check_color warns on non-3 length; pymodaq_gui PyQt6 theming test segf |
| 2026-12-10-merge-T-pymodaq_data-019-r1 | optimize-merge | ok | 2.5 | 9496 | T-pymodaq_data-019: blocked — review: PlotColors.check_color now raise |
| 2026-12-10-run-T-pymodaq_data-020 | optimize-run | ok | 3.0 | 6422 | int add_array: non-finite fill -> 0, 2 tests, both Qt bindings green |
| 2026-12-10-merge-T-pymodaq_data-020-r1 | optimize-merge | ok | 6.3 | 6746 | T-pymodaq_data-020: done — PR #82 open, awaiting the human: registry r |

## Done so far
- tasks done: 86; PRs merged into dev_agent: 77
