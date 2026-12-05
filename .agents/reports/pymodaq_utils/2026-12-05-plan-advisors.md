# /optimize-plan pymodaq_utils — 2026-12-05 — advisor opinions (input to triage)
scan: .agents/scans/pymodaq_utils-1f385d8133a1.md  sha256 f9247741f60abd64921097bef6acffd69c9fededb587d2271481d7ec1c78d71d
base: dev_agent 92e299c4f   grill constraints: config-isolation, config-reconcile (answered, see .agents/grill/)

## advisor-performance
1. scaffold.py:146,159,170,177,296 plugin template emits deprecated `ThreadCommand('Update_Status', [...])`; enum is ThreadStatus.UPDATE_STATUS (pymodaq/control_modules/thread_commands.py:23); dispatcher accepts legacy via deprecated branch (pymodaq/control_modules/utils.py:415,422-427). Recommend template switch (needs compat review; enum lives in pymodaq, layering!).
2. ThreadCommand.__init__ (utils.py:365-368) no enum validation; rejecting would be public-API change. Optional warning.
3. Locks (singleton.py, config.py:513,536) reviewed: no defect.
4. No processEvents / Qt threading in scope.
5. Radon hot spots are complexity, not runtime; no profiler data (unverified).

## advisor-quality
False positives (keep): serialize/factory.py:3, serializer.py:3 F401 back-compat re-exports; serializer_legacy.py:13 (string annotations); safe_pickle.py:53 `pid` (override signature); factory.py:29 B024 ObjectFactory (deliberate ABC); __init__.py:37 F401 (prefer noqa+comment); vulture 60-79% public API.
Real low-risk: abstract.py:12 F401 abstractmethod (but see compat: used by core!); packages.py:155 F541; utils.py:648, 709 SIM103; plugin_tools/readme.py:279 SIM102.
Medium: B006 mutable defaults array_manipulation.py:149, math_utils.py:606, utils.py:464/481/517; radon plugin_tools/rules.py:690 F(65), :495 E(38) etc., utils.py:68 _literal_value F(42) (needs snapshot tests on messages); jscpd serialize/mysocket.py vs mysocket.py (14 lines).
Not worth: ruff style counts (hard rule 5).

## advisor-compat
abstract.py:12 abstractmethod is imported by pymodaq/utils/h5modules/module_saving.py:16 -> KEEP.
serialize re-exports, __init__.py:37 re-export, ObjectFactory ABC (used by scanner/scan_factory.py, scan_selector.py): keep.
B006 defaults -> changes public signature, needs shim/deprecation per hard rule 1 (note: None+local default keeps call behaviour; signature repr changes).
check_plugin public entry points (check_plugin_package, check_plugin_file, check_extension_files, main) keep signatures; rules.py `_honour_noqa` rebinding near line 850 must be preserved by any refactor.
Entry-point groups and legacy_to_current.rst: consistent, no gap.

## advisor-docs
Don't remove abstractmethod / __init__ re-exports (documented in module docstring and callablesfrom4to5.csv).
llms.txt links all valid; legacy_to_current matches deprecation_msg calls.
Gaps: packages.py:173 `.. deprecated:: 5.4.0` but no 5.4 changelog (docs/src/changelogs ends at release_5_3.rst; version unverified).
find_index defined twice: array_manipulation.py:75 and math_utils.py:177; only math_utils documented; equivalence unverified.
Sphinx warnings unverified (no build log).

## Open findings (findings.py list --scope pymodaq_utils --status open, verbatim)
```
open     pymodaq_utils      seen 1x  Reconcile config files with the template at load (scalar<->list, retype reset, new default follows untouched keys, migrations + snapshot, backup first). Open points from review: list->scalar loses user elements, .bak files unbounded on branch switches, snapshot overwritten each load, no cross-process lock (public API: proposed)
         key: config.py:BaseConfig.load|schema reconcile
         evidence: .agents/research/config-schema.md (prototype agent-rd/config-schema @272b75d0e); reviewed in session 2026-11-23
open     pymodaq_utils      seen 1x  At pytest exit, save() guard logging and CustomConfig atexit lambdas emit 'I/O operation on closed file' / get_set_path traceback
         key: config.py:atexit save guard|closed-stream logging noise
         evidence: config.py:485, 694, 113-115; cause unverified
open     pymodaq_utils      seen 1x  test_get_set_config_dir and TestCopy.test_copy_default still use the real config folders
         key: tests:real user/system config folders still used
         evidence: 
open     pymodaq_utils      seen 1x  the full config_test.py run still writes test.toml into the real ~/.pymodaq/config (likely TestCopy.test_copy_default/test_copy_source; which one unverified)
         key: packages/pymodaq_utils/tests/config_test.py:TestCopy|shared real folders
         evidence: .agents/reports/pymodaq_utils/2026-11-24-pr-review-T-pymodaq_utils-013-r1.md
open     pymodaq_utils      seen 1x  "--- Logging error ---" printed at interpreter exit for the 'Not saving config' warning (stream closed; unverified whether it also appears on dev_agent)
         key: packages/pymodaq_utils/tests/config_test.py:atexit save|logging error at exit
         evidence: .agents/reports/pymodaq_utils/2026-11-24-pr-review-T-pymodaq_utils-013-r1.md
open     pymodaq_utils      seen 1x  task.py start (port-on-conflict path) writes registry.py on dev_agent then switches to the new branch with registry.jsonl uncommitted; checks refuses until committed
         key: task.py:start|registry left dirty on rework-port
         evidence: run 2026-11-24-run-T-pymodaq_utils-007-r1
open     pymodaq_utils      seen 2x  GlobalConfig()('utils', ...) reads through BaseConfig.__getitem__, so the singular/plural fallback in Config.__call__ (backend/debug_level/dynamic) never applies to it
         key: packages/pymodaq_utils/src/pymodaq_utils/config.py:GlobalConfig.__getitem__|bypasses Config.__call__
         evidence: .agents/reports/pymodaq_utils/2026-11-24-pr-review-T-pymodaq_utils-007-r2.md, .agents/reports/pymodaq_utils/2026-11-24-pr-review-T-pymodaq_utils-007-r3.md
open     pymodaq_utils      seen 1x  docstring says it is raised only for a missing key path; set_logger now also raises it for a wrong value type
         key: packages/pymodaq_utils/src/pymodaq_utils/config.py:ConfigError|docstring now incomplete
         evidence: .agents/reports/pymodaq_utils/2026-11-24-pr-review-T-pymodaq_utils-007-r3.md
open     pymodaq_utils      seen 1x  Utils suite prints 6 '--- Logging error ---' blocks (Not saving config utils under pytest)
         key: pymodaq_utils/tests:logging-error-not-saving-config
         evidence: 
open     pymodaq_utils      seen 3x  legacy_to_current.rst was stale: regenerating added an unrelated pymodaq_utils.packages.get_entrypoints entry
         key: legacy-to-current-stale
         evidence: M06 specialist ran docs/legacy_to_current.py; the output included the get_entrypoints deprecation that had never been regenerated; kept in the M06 branch since it is the script's output, pre-existing on base under pyqt6 and pyside6 in task.py checks 2026-12-05-run-T-pymodaq-001, PR #35 CI all 4 test jobs (attempts 1-3): only failure, 919 passed
```

## decider-triage (round 1)
K1 test-quality medium: whole-session config isolation (follow-up T-013, after PR #23): tests/conftest.py hook sets PYMODAQ_CONFIG_DIR before config is built; config_test.py:76-79,91-109 (test_get_set_config_dir, TestCopy); config.py:477-487 only if repro shows library cause. Tests yes, API no. Findings merged: atexit-closed-stream, real-folders, TestCopy, logging-error-at-exit, logging-error-not-saving-config.
K2 refactor high: reconcile part 1 (retype reset, list->scalar reset, missing keys, .bak last 3, one warning, atomic write; core configs only): config.py:440-467 BaseConfig.load + helpers, new tests/config_schema_test.py. API yes. Finding: schema reconcile; GlobalConfig.__getitem__ finding merged as acceptance test (scalar debug_level comes back as list).
K3 refactor high: reconcile part 2 (snapshot only when template changed, untouched keys follow new default, config_schema_version + migrations opt-in for plugins, docs page). After K2. API yes.
K4 docs low: ConfigError docstring config.py:298-299 also covers wrong value type (logger.py:41-43).
K5 refactor medium: plugin_tools/scaffold.py:146,159,170,177,296 template emits ThreadStatus.UPDATE_STATUS (text only, never imported in pymodaq_utils); check enum exists in oldest supported pymodaq.
Findings: task.py registry dirty -> tool track (agent-tool/*), not product; legacy-to-current-stale -> drop (fixed by PR #34, legacy_to_current.rst:377).
Dropped advisor items: B006, F401 re-exports, radon, jscpd (repeat of earlier plans); packages.py:155 F541 (T-011 owns packages.py); SIM103 churn; ThreadCommand validation (API); find_index + 5.4 changelog (unverified).
