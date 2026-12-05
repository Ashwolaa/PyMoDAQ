# /optimize-plan pymodaq_data — 2026-12-05 — advisors, open findings, triage
scan: .agents/scans/pymodaq_data-b4ac15ddfea2.md (sha256 4730a1ae1a44d1d475c173413034cc854537ee9e9ae6f90a504f63c6a4863dc1)
base: dev_agent 330eafa91. No answered grill for pymodaq_data. advisor-uxui not run (scope not in [scopes].ui).

## Open findings (findings.py list --scope pymodaq_data --status open, verbatim)
```
open     pymodaq_data       seen 1x  numpy_func.py:47 returns NotImplementedError instead of raising/returning NotImplemented
         key: pymodaq_data:numpy_func-returns-notimplemented
         evidence: packages/pymodaq_data/src/pymodaq_data/numpy_func.py:47
open     pymodaq_data       seen 1x  Unverified ruff bug-risk items: B007 loop vars, B018 data.py:1718, F811 append data.py:4226/4241, backends.py:345 unreachable, hyperspy.py:57 data_array
         key: pymodaq_data:bugrisk-unverified-batch
         evidence: .agents/scans/pymodaq_data-984e3312136d.md
open     pymodaq_data       seen 1x  numpy_func.py:47 returns NotImplementedError instead of raising it
         key: numpy_func-47
         evidence: packages/pymodaq_data/src/pymodaq_data/numpy_func.py:47
open     pymodaq_data       seen 1x  data.py:4225 and :4240 redefine append (F811)
         key: data-append-f811
         evidence: packages/pymodaq_data/src/pymodaq_data/data.py
open     pymodaq_data       seen 1x  exporters/hyperspy.py:57 assigns data_array, never used (F841)
         key: hyperspy-57-f841
         evidence: packages/pymodaq_data/src/pymodaq_data/h5modules/exporters/hyperspy.py:57
```

## advisor-quality
Act: (1) B028 stacklevel data.py:1502,1505,1566,1881,1913,1918,2070,2075 — low. (2) B012 return in finally h5modules/utils.py:31-32 — medium, needs test. (3) backends.py:348 unreachable pass — low. (4) backends.py:1332 F811 metadata: importlib.metadata import line 12 unused, shadowed — low. (5) B006 data.py:3542,3573,3603,3648, saving.py:298,310 — medium, signatures. (6) B018 data.py:1755 bare self.shape — medium. (7) hyperspy.py:57 F841 — low.
Don't: F811 append data.py:4256/4262/4277 = multipledispatch overloads (false positive); vulture ignored/exc_* = false positives; numpy_func HANDLED_UFUNCS F401 used by data.py:40; B027 by design; __init__ / h5modules/__init__ / saving.py F401 = public re-exports (hard rule 1).
Low value: style counts (hard rule 5), SIM*, radon C/D (refactor only with plan+coverage), jscpd 3.28% (data.py:1633-1651 vs 1928-1946, process_to_scalar.py:194-214 vs 221-241).

## advisor-performance
processEvents: none live. (1) file_copy.py:220-223/318-324 timer race: fired timer pops a newer timer, two threads copy into same .part — medium, unverified by test. (2) file_copy.py:274-275/282/306-308 double hashing on large files — low-medium. (3) add/remove_listener without lock — low. (4) pending-copies JSON per-process lock only — low. (5) import-time copier + atexit — info.

## advisor-docs
llms.txt links verified. Undocumented public names: DataDimError, DataDimWarning, register_exporter, H5Exporter, PlotterBase, PlotterFactory, backends_available, InvalidExport, InvalidSave — owner decision. Prose in data_objects.rst / saving_loading_data.rst unverified.

## advisor-compat
(1) entry-point groups pymodaq.h5_representations / pymodaq.h5_semantics (representations.py:180) not in plugin_tools checks.py:46-48, rules.py:80-85, scaffolds, daq_utils.py:36 — public extension point, decision. (2) vs upstream/dev: pymodaq_data.data no longer binds ureg, ABCMeta, Type; exporter.py no longer binds H5Backend; data_saving.py no longer binds DataToExport, DataDistribution — hard rule 1 if plugins use them (external unverified). (3) finally/except changes: no API impact. (4) legacy_to_current.rst byte-identical. (5) B006 = API, decider needed.

## Triage
PR #16 (T-001) is merged on dev_agent (registry.jsonl:13); plan line stale.
Kept:
- T-002 numpy_func.py:46-47 return NotImplementedError -> raise / data.py:1217 return NotImplemented (as data.py:1230). hygiene, low, adds a test. keys: pymodaq_data:numpy_func-returns-notimplemented, numpy_func-47.
- T-003 dead statements data.py:1755, backends.py:348, hyperspy.py:57 + B028 stacklevel data.py:1502,1505,1566,1881,1913,1918,2070,2075. hygiene, low. keys: hyperspy-57-f841, pymodaq_data:bugrisk-unverified-batch.
- T-004 file_copy.py:216-223,318-324 timer race (pop only own timer). refactor, medium, adds race test. new finding.
- T-005 deprecation shims (module __getattr__ + deprecation_msg) for ureg (data.py), H5Backend (exporter.py), DataToExport/DataDistribution (data_saving.py); not ABCMeta/Type. refactor, medium, public API, adds tests.
Dropped: data-append-f811 + F811 part of batch (@dispatch overloads, data.py:4255-4277); B007 (cosmetic, hard rule 5); backends.py metadata import (used lines 708,724); B012 utils.py:31-32 (deliberate); B006 (public signatures, no bug found); double hashing (deliberate integrity check); listener/JSON locks (low value); jscpd/radon (over cap); undocumented names (owner's call, deferred); entry-point groups -> pymodaq_utils finding.

## Decisioners
- T-002: compat-risk approve (low; keep TypeError, leave data.py:1213); test-change approve (low; test must fail on current code). Arbiter's 1213 hint overridden by compat-risk condition.
- T-003: compat-risk approve (low; stacklevel reaches user code only at 1913,1918,2070,2075); triage-2 approve with hyperspy.py:57 excluded (exporter broken) -> stricter condition applied.
- T-004: compat-risk approve (medium; identity check only, no per-path lock); test-change approve (medium; deterministic test, 20x).
- T-005: round 1 compat-risk approve plain imports / test-change approve shims -> round 2 test-change approve plain imports. data_saving part dropped (verified: data_saving.py:19 still binds both). git diff upstream/dev confirms ureg and H5Backend removed.
- Arbiter: separate PRs, order T-002 -> T-003 -> T-005.
New findings filed: pymodaq_data:hyperspy-exporter-broken, pymodaq_data:file-copy-timer-race, pymodaq_data:removed-reexports-pr16, pymodaq_utils:h5-entrypoint-groups-unchecked. Stale plan line T-001 fixed (PR #16 merged).
