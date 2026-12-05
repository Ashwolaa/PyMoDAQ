# Consortium status — generated 2026-12-05 12:28 by `scripts/status.py`

Do not edit: regenerate with `python3 .agents/scripts/status.py --write`. Design: `.agents/BRIEFING.md`.

## Now
- `dev_agent` at `ff8e8a80d`; 415 commits ahead of upstream/dev (71 files changed, 947 insertions(+), 232 deletions(-))
- today: runs 9/20, specialist_runs 5/10, prs_opened 4/6, reviews 4/10; outcomes: ok 9
- last /usage reading: 2026-12-05T11:27:59.454000+00:00  session 30% (resets Dec 5, 1pm (Europe/Paris))  week 80% (resets Dec 6, 12am (Europe/Paris))
- next cycle step: `run T-pymodaq-007 .agents/plans/2026-11-28-pymodaq.md`

## Needs you
- grill pending: **pymodaq-managers-entrypoint** (pymodaq) — answer with `/optimize-grill pymodaq-managers-entrypoint`
- blocked: **T-pymodaq-002** — blocked — vetoed by both: qtpy has no PyQt6 QtStateMachine; owner to confirm states.py as a hard-rule-6 exception
- blocked: **T-pymodaq-003** — blocked — PR CI red: NEW-FAILURE pymodaq | tests (ubuntu-latest, 3.12, pyside6) | failed tests/utils/legacy_to_current_test.py::test_page_is_up_to_date | gh run view 47501
- blocked: **T-pymodaq-004** — blocked — PR CI red: NEW-FAILURE repo | compile-doc | exit 100 | gh run view 47508085228 --log-failed -R Ashwolaa/PyMoDAQ
- blocked: **T-pymodaq-005** — blocked — PR CI red: NEW-FAILURE repo | compile-doc | exit 100 | gh run view 47512669795 --log-failed -R Ashwolaa/PyMoDAQ
- blocked: **T-pymodaq-006** — blocked — vetoed by both: not status colours; re-triage as a ThemeColor task if wanted
- blocked: **T-pymodaq-008** — blocked — vetoed by decider-test-change: fix as written weakens asserts; re-scope as root-cause task

## In flight
- T-pymodaq-007 Fix the "Enable scripting" tooltip — approved — owner, 2026-12-04
- T-pymodaq-010 Use ThreadStatus enum members instead of raw strings — approved
- T-pymodaq-011 None sentinel for mutable default arguments — approved — owner, 2026-12-04

## Open findings (go to the next /optimize-plan of their scope)
- [pymodaq_data] numpy_func.py:47 returns NotImplementedError instead of raising/returning NotImplemented
- [pymodaq_data] Unverified ruff bug-risk items: B007 loop vars, B018 data.py:1718, F811 append data.py:4226/4241, backends.py:345 unreachable, hyperspy.py:57 data_arr
- [pymodaq_data] numpy_func.py:47 returns NotImplementedError instead of raising it
- [pymodaq_data] data.py:4225 and :4240 redefine append (F811)
- [pymodaq_data] exporters/hyperspy.py:57 assigns data_array, never used (F841)
- [pymodaq_utils] Reconcile config files with the template at load (scalar<->list, retype reset, new default follows untouched keys, migrations + snapshot, backup first
- [agents] A merge run that ends blocked before decide/gate cannot be closed (merge.py close: 'nothing decided yet'), so it gets no ledger line: both M12 runs on
- [agents] task.py checks waited ~20 min per attempt on a hung pytest (2% CPU) and the agent retried 3 times (~60 min) without a stack dump; add per-test timeout
- [agents] No notion of known-flaky tests: a flaky pyqt6 test (state_manager_test, 3 of 5 plain dev_agent runs) and the random pyside6 abort block merges as CI r
- [agents] The merge agent filed a new finding (pyqt6-suite-stalls-2026-11-23, blamed Xvfb) instead of linking the existing M06 hang finding; findings add should
- [agents] findings.py add only accepts ci-upstream/review/run/plugin, and /optimize-research does not file its proposed tasks as findings, so research notes nev
- [agents] status.py next ranks a rework after fresh tasks, but a fresh task that depends on the blocked one (T-013 on T-012) is picked and refused: the wheel st
- [pymodaq_utils] At pytest exit, save() guard logging and CustomConfig atexit lambdas emit 'I/O operation on closed file' / get_set_path traceback
- [pymodaq_utils] test_get_set_config_dir and TestCopy.test_copy_default still use the real config folders
- [pymodaq_utils] the full config_test.py run still writes test.toml into the real ~/.pymodaq/config (likely TestCopy.test_copy_default/test_copy_source; which one unve
- [pymodaq_utils] "--- Logging error ---" printed at interpreter exit for the 'Not saving config' warning (stream closed; unverified whether it also appears on dev_agen
- [pymodaq_utils] task.py start (port-on-conflict path) writes registry.py on dev_agent then switches to the new branch with registry.jsonl uncommitted; checks refuses 
- [pymodaq_utils] GlobalConfig()('utils', ...) reads through BaseConfig.__getitem__, so the singular/plural fallback in Config.__call__ (backend/debug_level/dynamic) ne
- [pymodaq_utils] docstring says it is raised only for a missing key path; set_logger now also raises it for a wrong value type
- [pymodaq_utils] Utils suite prints 6 '--- Logging error ---' blocks (Not saving config utils under pytest)
- [pymodaq_scripting] No autodoc page for pymodaq_scripting: :class:/:mod: targets in scripting docs do not resolve
- [pymodaq_gui] tests/managers/action_manager_test.py::test_icon_qt fails on base (PyQt6 and PySide6, offscreen)
- [pymodaq_gui] The 6 touched files still have other unused imports (e.g. roi.py LinearRegionItem, Slot; pixmap.py QByteArray, QObject; filter.py QtCore, roi_format),
- [pymodaq_gui] flake8 on pymodaq_gui prints SyntaxWarning invalid escape '\*' at <unknown>:457 (file not identified)
- [pymodaq] PIDRunner with default setpoints=[] raises IndexError at setpoints[ind]
- [pymodaq] PySide6 pymodaq suite aborts randomly (rc 134) and task.py keeps only the last 400 chars, so the faulthandler stack is lost
- [pymodaq_utils] legacy_to_current.rst was stale: regenerating added an unrelated pymodaq_utils.packages.get_entrypoints entry
- [pymodaq] CI tests-pymodaq.yml tests (ubuntu-latest, pyside6): crash (Fatal Python error: Segmentation), also on upstream/dev
- [repo] compile-doc.yml setup: apt install fails with 404 (libegl-mesa0, stale index, no apt-get update / --fix-missing); infra, not branch-caused
- [pymodaq] PySide6 pymodaq suite aborted (core dump) after ~70 tests, green on rerun
- [pymodaq] dev_agent: legacy_to_current_test::test_page_is_up_to_date fails on the base itself; ci.py calls it NEW-FAILURE (not on upstream/dev), blocking every 
- [repo] compile-doc fails in setup: apt 404 on libegl-mesa0 (stale package index)
- [pymodaq] CI compile-doc fails in "Setup compilation environment": apt-get 404 on a stale mesa package (no apt update before install?); blocked PR #34 and PR #3

## Recent runs
| run | command | outcome | min | out tok | note |
|---|---|---|---|---|---|
| 2026-11-28-plan-pymodaq | optimize-plan | ok | 6.7 | 140567 |  |
| 2026-12-04-run-T-pymodaq_utils-M06 | optimize-run | ok | 46.2 | 13024 | pyside6 pymodaq suite aborted once (rc 134, no test id), green on reru |
| 2026-12-05-merge-T-pymodaq_utils-M06-r1 | optimize-merge | ok | 38.1 | 11935 | T-pymodaq_utils-M06: blocked — PR CI red: NEW-FAILURE repo / compile-d |
| 2026-12-05-run-T-pymodaq-001 | optimize-run | ok | 18.7 | 4955 | dead ini_stage_init body removed (-40 lines); pyqt6/pyside6 green exce |
| 2026-12-05-run-T-pymodaq-003 | optimize-run | ok | 20.5 | 8360 | B012 fixed in 4 helpers; outer except widened to Exception+warning in  |
| 2026-12-05-merge-T-pymodaq-003-r1 | optimize-merge | ok | 46.5 | 13595 | T-pymodaq-003: blocked — PR CI red: NEW-FAILURE pymodaq / tests (ubunt |
| 2026-12-05-run-T-pymodaq-004 | optimize-run | ok | 19.9 | 4783 | 3 bare excepts -> Exception + logger.debug; checks green bar pre-exist |
| 2026-12-05-merge-T-pymodaq-004-r1 | optimize-merge | ok | 31.3 | 6888 | T-pymodaq-004: blocked — PR CI red: NEW-FAILURE repo / compile-doc / e |
| 2026-12-05-run-T-pymodaq-005 | optimize-run | ok | 20.0 | 7115 | 9 lines, 3 files; pyqt6 942 passed, pyside6 942 passed (12.6 min vs 4. |
| 2026-12-05-merge-T-pymodaq-005-r1 | optimize-merge | ok | 40.6 | 7327 | T-pymodaq-005: blocked — PR CI red: NEW-FAILURE repo / compile-doc / e |

## Done so far
- tasks done: 37; PRs merged into dev_agent: 31
