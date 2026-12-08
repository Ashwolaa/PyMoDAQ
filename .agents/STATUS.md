# Consortium status — generated 2026-12-08 20:05 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `570dd7135`; 817 commits ahead of upstream/dev (116 files changed, 2271 insertions(+), 389 deletions(-))
- today: runs 9/20, specialist_runs 6/10, prs_opened 3/6, reviews 4/10; outcomes: ok 9
- last /usage reading: 2026-12-08T19:02:57.879000+00:00  session 3% (resets Dec 9, 1am (Europe/Paris))  week 27% (resets Dec 13, 12am (Europe/Paris))
- next cycle step: `plan pymodaq_data`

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
- [pymodaq_utils] pip freeze takes 7-11 s on WSL; a product-side faster path (importlib.metadata) would speed test_freeze and first pymodaq import
- [pymodaq_utils] real pip freeze costs 7-11 s wall time per call (test_freeze and every first pymodaq import); a faster product-side listing would be its own task (unv
- [pymodaq_utils] DeSerializer.bytes_deserialization unpacks 2 values from get_apply_deserializer, which returns one: ValueError
- [pymodaq_utils] Socket.check_receiving never returns data it reads, runs split_nbytes on its argument; no caller found
- [pymodaq_data] test audit (assertion-free): tests/h5module_test/saving_test.py::TestH5SaverLowLevel::test_add_string_array (line 84) — body is `#todo` then `pass`; c
- [pymodaq_data] test audit (assertion-free): tests/h5module_test/saving_test.py::TestH5SaverLowLevel::test_incremental_group (line 148) — body is the comment `# "todo
- [pymodaq_data] test audit (assertion-free): tests/h5module_test/data_saving_test.py::TestDataToExportSaver::test_save[tables|h5py] (line 675) — only `h5saver = creat
- [pymodaq_data] test audit (assertion-free): tests/h5module_test/data_saving_test.py::TestDataToExportExtendedSaver::test_save[tables|h5py] (line 806) — ends with `da
- [pymodaq_data] test audit (other): tests/h5module_test/swmr_test.py::TestSWMRCloseFileReconciles::test_close_file_never_reads_raw_group_path_without_swmr (line 314) 
- [pymodaq_data] test audit (other): tests/h5module_test/data_saving_test.py::TestUnitsAndExtraAttributesInAllSavers::test_simple_saver / test_extended_saver / test_en
- [pymodaq_data] test audit (other): 4 skipped tests representations_test.py lines 223, 234, 324, 341 — skip reason "could not import 'rdflib'" in the venv ~/.venvs/py
- [pymodaq_data] test audit (other): tests/matplotlib_plotter_test.py (both tests) — skipped on both backends: `SKIPPED tests/matplotlib_plotter_test.py:4: could not i
- [pymodaq_data] test audit (other): tests/processeor_test.py (whole file) — contains no `def test_*` and no `assert`: lines 8-39 are module-level code (builds a DataP
- [pymodaq_data] test audit (assertion-free): tests/plotting_utils_test.py::TestPlotColor::test_get_item — lines 15-20: loop of `pcolor[item]`, the result `color` is n
- [pymodaq_data] test audit (assertion-free): tests/plotting_utils_test.py::TestPlotColor::test_iter — lines 27-31: `np.array(pcolor)` and a list comprehension, no ass
- [pymodaq_data] test audit (other): tests/plotting_utils_test.py::TestPlotColor::test_len — line 23 `N = random.randrange(10) + 1` is unseeded (module `random`); the 
- [pymodaq_data] test audit (duplicate): tests/data_test.py::TestDataWithAxesUniform::test_axis_index[-1], [0], [1], [3] — the parametrized `index` is never used as in
- [pymodaq_data] test audit (duplicate): tests/serializer_test.py::test_dwa_serialization_deserialization vs ::test_dwa_serialization_keeps_every_field — both round-tr
- [pymodaq_data] test audit (duplicate): tests/serializer_test.py::test_dte_serialization vs ::test_dte_serialization_keeps_extra_attributes_and_children — both round-
- [pymodaq_data] test audit (other): tests/config_test.py (7 tests) — pass, but all read the live user config (`Config("data")`); on this machine it logs `Not saving c
- [pymodaq_data] test audit (other): tests/data_test.py::TestDataWithAxesUniform::test_axis, TestDataWithAxesSpread::test_nav_index and ::test_nav_axis_length — their 

## Recent runs
| run | command | outcome | min | out tok | note |
|---|---|---|---|---|---|
| 2026-12-07-merge-T-pymodaq_utils-027-r2 | optimize-merge | ok | 6.0 | 5360 | T-pymodaq_utils-027: done — PR #67 open, awaiting the human: plan show |
| 2026-12-08-run-T-pymodaq_utils-029 | optimize-run | ok | 4.1 | 5703 | test_import removed; config.py coverage 69% unchanged, USER covered at |
| 2026-12-08-merge-T-pymodaq_utils-029-r1 | optimize-merge | ok | 6.1 | 5386 | T-pymodaq_utils-029: done — PR #68 open, awaiting the human: a decider |
| 2026-12-08-run-T-pymodaq_utils-030 | optimize-run | ok | 12.9 | 13594 | test_cli_fix_classifiers: stub only pip freeze of first pymodaq import |
| 2026-12-08-merge-T-pymodaq_utils-030-r1 | optimize-merge | ok | 9.7 | 12393 | T-pymodaq_utils-030: done — PR #69 open, awaiting the human: plan show |
| 2026-12-08-run-T-pymodaq_utils-031 | optimize-run | ok | 6.2 | 8198 | tests for serialize legacy/utils/mysocket + plugin_testing; packages.p |
| 2026-12-08-merge-T-pymodaq_utils-031-r1 | optimize-merge | ok | 3.2 | 8174 | T-pymodaq_utils-031: blocked — review: Adds behaviour tests for the 0% |
| 2026-12-08-run-T-pymodaq_utils-031-r1 | optimize-run | ok | 5.2 | 4722 | rework r1: assert DeprecationWarning in shim test |
| 2026-12-08-merge-T-pymodaq_utils-031-r2 | optimize-merge | ok | 6.4 | 4423 | T-pymodaq_utils-031: done — PR #70 open, awaiting the human: plan show |
| 2026-12-08-run-T-pymodaq_data-006 | optimize-run | ok | 5.1 | 25496 | done — audit report .agents/reports/pymodaq_data/2026-12-08-test-audit |

## Done so far
- tasks done: 74; PRs merged into dev_agent: 67
