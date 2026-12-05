# Plan: pymodaq_utils — 2026-12-05

> **Correction note (owner, 2026-12-05, after merging PR #50 / T-019):** T-020 also makes the reconcile path of
> `BaseConfig.load` honour the pytest guard that `save()` uses (`_under_pytest()` + `PYMODAQ_CONFIG_DIR`): under
> pytest, `_reconcile_files` must not back up or rewrite a file outside the folder given by `PYMODAQ_CONFIG_DIR`
> (reconcile in memory only, or skip, and say which in the PR). Why: since #50 the pymodaq/gui/data test suites
> run on a developer machine can reset values in the real `~/.pymodaq` (with a .bak). Add a test for it. This
> stays inside T-020's files (`config.py`, its tests); if it pushes T-020 over the 300-line cap, split it out as
> its own task and say so.
base commit: 92e299c4f   mode: run
scan: .agents/scans/pymodaq_utils-1f385d8133a1.md (sha256 f9247741f60abd64921097bef6acffd69c9fededb587d2271481d7ec1c78d71d)
Constraints: grill config-isolation and config-reconcile (both answered, `## Direction`). Advisor opinions, open findings (verbatim) and triage: .agents/reports/pymodaq_utils/2026-12-05-plan-advisors.md
Order (decider-arbiter, binding): T-017 now; T-018 after PR #23 (T-013) merged; T-019 after T-018 (if T-018 edits config.py save(), it merges before T-019 branches); T-020 only after T-019's PR merged, fresh branch off dev_agent. T-021 independent.
Findings not turned into product tasks: `task.py:start|registry left dirty on rework-port` → tool track (agent-tool/*), left open; `legacy-to-current-stale` → closed (fixed by PR #34, legacy_to_current.rst:377).
Dropped advisor items: B006 defaults, F401 re-exports (abstractmethod used by pymodaq module_saving.py:16), radon, jscpd (repeats of earlier plans); packages.py:155 F541 (T-011 owns packages.py); SIM103 churn; ThreadCommand enum validation (public API); find_index duplication and 5.4 changelog (unverified).

## T-pymodaq_utils-017 ConfigError docstring names the wrong-value-type case
- scope: pymodaq_utils/config.py   specialty: docs
- risk: low
- files: `packages/pymodaq_utils/src/pymodaq_utils/config.py:298-299` (raise sites: `config.py:367`, `logger.py:41-46`)
- finding: packages/pymodaq_utils/src/pymodaq_utils/config.py:ConfigError|docstring now incomplete
- conditions: docstring text only, no rename or base change, no reformat (hard rule 5); word it generally ("a config value of the wrong type", e.g. debug_level in set_logger), so it stays true after T-019
- verdicts: decider-compat-risk: approve — docstring only, low; decider-triage (2nd): approve — verified both raise sites, low; arbiter: separate PR, first
- status: done — PR #42 merged (auto: low risk, approved by decider-compat-risk, decider-triage, reviewer approve, 6 lines, no tests/UI/API)

## T-pymodaq_utils-018 Session-wide config isolation for the pymodaq_utils tests
- scope: pymodaq_utils/tests   specialty: test-quality
- risk: medium (tests)
- files: `packages/pymodaq_utils/tests/conftest.py` (pytest_configure / module-level PYMODAQ_CONFIG_DIR + get_set_local_dir.cache_clear(); keep isolated_config_dir fixture), `config_test.py:76-79` (test_get_set_config_dir), `config_test.py:91-109` (TestCopy); `config.py:477-487` only if a written repro shows the exit-time logging errors come from the library
- finding: config.py:atexit save guard|closed-stream logging noise; tests:real user/system config folders still used; packages/pymodaq_utils/tests/config_test.py:TestCopy|shared real folders; packages/pymodaq_utils/tests/config_test.py:atexit save|logging error at exit; pymodaq_utils/tests:logging-error-not-saving-config
- depends on: PR #23 (T-pymodaq_utils-013) merged
- conditions: every existing assertion kept (hard rule 2), only the write location changes; test-agent justification + coverage diff of config.py (not lower) in the branch report; the three tests that unset the var (`config_test.py:345,376,397`) must also leave the real folder untouched (e.g. temp HOME); keep override tests 345-418; show ~/.pymodaq unchanged after a full run under pyqt6 and pyside6; any save() guard edit keeps its no-op behaviour for plugin suites; fork only, no h5manager
- verdicts: decider-compat-risk: approve — tests only, medium; decider-test-change: approve — moves writes, removes nothing, with conditions
- status: done — PR #44 open, awaiting the human: registry risk is medium; plan risk is medium; touches tests: packages/pymodaq_utils/tests/config_test.py, packages/pymodaq_utils/tests/conftest.py

## T-pymodaq_utils-019 Reconcile on load, part 1: retyped keys, list->scalar, backups
- scope: pymodaq_utils/config.py   specialty: refactor
- risk: high (public API, rewrites user files)
- files: `packages/pymodaq_utils/src/pymodaq_utils/config.py:440-467` (BaseConfig.load + private helpers), new `packages/pymodaq_utils/tests/config_schema_test.py`
- finding: config.py:BaseConfig.load|schema reconcile; packages/pymodaq_utils/src/pymodaq_utils/config.py:GlobalConfig.__getitem__|bypasses Config.__call__ (acceptance test only)
- depends on: T-pymodaq_utils-018 merged
- conditions: per grill config-reconcile: retyped key and list->scalar reset to template default, missing keys added, `<file>.<stamp>.bak` last 3 kept, one warning, atomic write, no lock; off in BaseConfig, switched on only by the core Config classes (utils, data, gui, pymodaq), CacheConfig off, plugin configs untouched (veto otherwise); load/__call__/__getitem__/save signatures unchanged, helpers private; reconcile before the user file is read in (before config.py:466-467) so atexit save does not write stale values back; keep the save() pytest guard as is; tests only in temp PYMODAQ_CONFIG_DIR, assert every Direction point + scalar debug_level comes back as template value; no existing test weakened, config.py coverage not lower; ≤300 lines else split; layering + both Qt bindings; fork only; update T-017 docstring if raise conditions change
- verdicts: decider-compat-risk: approve — matches Direction, high, conditions; decider-test-change: approve — new test file only, conditions; arbiter: after T-018
- status: done — PR #50 open, awaiting the human: registry risk is high; plan risk is high; touches tests: packages/pymodaq_utils/tests/config_schema_test.py; touches a UI scope: packages/pymodaq/src/pymodaq/ut

## T-pymodaq_utils-020 Reconcile on load, part 2: snapshot, new defaults, migrations
- scope: pymodaq_utils/config.py   specialty: refactor
- risk: high (public API, user data)
- files: `packages/pymodaq_utils/src/pymodaq_utils/config.py` (template snapshot, untouched-key defaults, `config_schema_version: Optional[int] = None` + migrations), `packages/pymodaq_utils/tests/config_schema_test.py` (additions), a hand-written docs page on versioning a plugin template
- finding: config.py:BaseConfig.load|schema reconcile (second half)
- depends on: T-pymodaq_utils-019 PR merged; fresh branch off dev_agent
- conditions: snapshot rewritten only when the template changed; "untouched" = user value equals old snapshot value; no snapshot → no default changes, only write it; subclass without config_schema_version byte-identical (test with a plugin-style subclass); backup + one warning + atomic write before any migration; no versioned snapshot, no warn-only; do not weaken T-019 tests; split into PRs (snapshot+defaults / migrations+opt-in / docs) if >300 lines; no legacy_to_current/README edits by hand; fork only; both Qt bindings
- verdicts: decider-compat-risk: approve — matches Direction, high, conditions; decider-test-change: approve — new tests only, conditions
- status: done — PR #52 open, awaiting the human: registry risk is high; plan risk is high; touches tests: packages/pymodaq_utils/tests/config_schema_test.py

## T-pymodaq_utils-021 Plugin scaffold emits ThreadStatus.UPDATE_STATUS
- scope: pymodaq_utils/plugin_tools   specialty: refactor
- risk: low (template text only; adds a test)
- files: `packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/scaffold.py:146,159,170,177,296` (and template headers near :44 and :193), `packages/pymodaq_utils/tests/plugin_scaffold_test.py` (new assertion)
- conditions: emit `ThreadCommand(ThreadStatus.UPDATE_STATUS, '<msg>')` with a plain string, not a list; add `from pymodaq.control_modules.thread_commands import ThreadStatus` to both MOVE and VIEWER templates (text only, never imported by pymodaq_utils; layering_test parses real imports only); confirm the oldest pymodaq the scaffold targets (rules.py:351 suggests >=5.2.0) has the enum (`git log -S "UPDATE_STATUS = 'update_status'"` vs upstream tags), veto if not; test that generated text has no 'Update_Status' and has the import; no reformat (hard rule 5)
- verdicts: decider-compat-risk: approve — low, conditions; decider-triage (2nd): approve — low, enum present in tree, first release unverified
- notes: stays proposed because it adds a test (rule: tests stay proposed)
- status: done — PR #45 open, awaiting the human: touches tests: packages/pymodaq_utils/tests/plugin_scaffold_test.py
