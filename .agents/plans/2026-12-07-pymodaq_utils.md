# Plan: pymodaq_utils — 2026-12-07
base commit: 191236e9f   mode: run

Order for the three config.py tasks (decider-arbiter, binding): 022, then 023, then 024; each branches from dev_agent after the previous one merged. On a rebase conflict the earlier-merged task's behaviour wins. PR #50 and PR #52 are merged per registry.jsonl (the 12-05 plan lines still say "open").

## T-pymodaq_utils-022 get_set_path: mkdir(parents=True) + deterministic fallback tests
- scope: pymodaq_utils/config.py   specialty: refactor
- risk: low
- files: `packages/pymodaq_utils/src/pymodaq_utils/config.py:117,125` (get_set_path), `packages/pymodaq_utils/tests/config_test.py` (additions)
- finding: config.py:get_set_path|mkdir without parents; config.py:114-121|system-dir fallback untested; packages/pymodaq_utils/src/pymodaq_utils/config.py:get_set_path|permissionerror-fallback-untested
- conditions: parents=True on both mkdir calls, signature unchanged, no reformat; tests use tmp_path for every base folder, monkeypatch Path.mkdir / Path.home to force PermissionError (never /etc, never the real home); call get_set_local_dir.cache_clear() around tests; add a test that a missing parent folder is created and that PYMODAQ_CONFIG_DIR to a missing nested folder no longer raises; additions only; <=300 lines; layering + both Qt bindings
- verdicts: decider-compat-risk: approve — API kept, only fixes a crash; decider-test-change: approve — additive tests, deterministic
- status: done — merged (PR #63)

## T-pymodaq_utils-023 Reconcile on load only for the four core Config classes
- scope: pymodaq_utils/config.py   specialty: refactor
- risk: medium (user files; behaviour only returns to pre-#50 for plugins)
- files: `packages/pymodaq_utils/src/pymodaq_utils/config.py:746` (Config._reconcile_on_load, e.g. __init_subclass__ resetting the flag unless the subclass sets it), `packages/pymodaq_utils/tests/config_schema_test.py` (additions)
- finding: config.py:_reconcile_on_load|inherited by Config subclasses; packages/pymodaq_utils/src/pymodaq_utils/config.py:Config|subclass inherits reconcile
- depends on: T-pymodaq_utils-022 merged
- conditions: key on "set in the class's own body", not a hard-coded class list (layering); the four core classes (utils:746, pymodaq_data/config.py:11, pymodaq_gui/config.py:11, pymodaq/utils/config.py:66) stay on; config_schema_test.py:46-48 pass unchanged; no config_test.py test using CustomPymodaqConfig may rely on reconcile; new plugin-style subclass test must fail on the old code (mutation evidence); config.py coverage not lower; no config_schema_version here (T-024); no get_set_path change
- verdicts: decider-compat-risk: approve — bug real, grill forbids it, private flag; decider-test-change: approve (round 2) — additive tests with binding conditions (round 1 veto asked for evidence only needed for deletions)
- status: done — merged (PR #64)

## T-pymodaq_utils-024 config_schema_version + migrations + plugin opt-in
- scope: pymodaq_utils/config.py   specialty: refactor
- risk: high (new public API, user data)
- extra_rounds: 1  (owner, 2026-12-07: four small precise findings in the r2 review)
- files: `packages/pymodaq_utils/src/pymodaq_utils/config.py` (BaseConfig docstring :412-423, gate at :590), `packages/pymodaq_utils/tests/config_schema_test.py` (additions)
- finding: config.py:config_schema_version|T-020 split remainder
- depends on: T-pymodaq_utils-023 merged
- conditions: gate exactly `_reconcile_on_load or config_schema_version is not None`; a plugin-style subclass without a version stays byte-identical (compare file bytes and directory listing before/after load()); backup, then migrations, then one warning, atomic write; version stored in the snapshot under config/.template_snapshots, never as a key in the user's toml; no versioned snapshot, no warn-only; before building grep scouted plugins for config_schema_version / migrations names and veto on collision; signatures of load/__call__/__getitem__/save unchanged; tests: migration runs, migration fails, backup + single warning, no-version subclass; do not weaken T-019/T-020 tests; <=300 lines else split migrations / opt-in; no legacy_to_current/README by hand; both Qt bindings; fork only
- verdicts: decider-compat-risk: approve — opt-in, nothing removed, conditions; decider-test-change: approve — additive, conditions
- status: done — PR #65 merged by the human

## T-pymodaq_utils-025 Docs page: versioning a plugin config template
- scope: docs   specialty: docs
- risk: low
- files: new page under `docs/src/developer_folder/`, entry in the hand-written toctree `docs/src/developer.rst`
- finding: config.py:config_schema_version|T-020 split remainder (docs part)
- depends on: T-pymodaq_utils-024 merged (document only names that exist then); (folding into the 024 change was optional; it is merged now)
- conditions: no edit of legacy_to_current.rst or README.rst
- verdicts: decider-compat-risk: approve — docs only, after T-024; decider-triage (2nd): veto — documents an API that does not exist yet (timing, not the idea). Both agree it must wait for T-024.
- status: done — PR #66 open, awaiting the human: a decider vetoed or blocked it in the plan; plan shows 1 approving decider(s), 2 needed

## T-pymodaq_utils-026 Entry-point groups pymodaq.h5_representations / pymodaq.h5_semantics in plugin_tools
- scope: pymodaq_utils/plugin_tools (+ pymodaq daq_utils)   specialty: refactor
- risk: medium (runtime change for external packages)
- files: `plugin_tools/checks.py:47`, `plugin_tools/rules.py:80-85`, `packages/pymodaq/src/pymodaq/utils/daq_utils.py:35`, `packages/pymodaq/tests/utils/entrypoint_groups_sync_test.py`
- finding: pymodaq_utils:h5-entrypoint-groups-unchecked
- verdicts: decider-compat-risk: veto — adding the groups to checks.py alone fails entrypoint_groups_sync_test (daq_utils.PLUGIN_ENTRYPOINT_GROUPS must match), editing daq_utils changes get_plugin_packages()/register_plugin_configs() at runtime (pymodaq scope), and FEATURE_FOLDERS hints would be wrong since hatch_build_plugins.py has no such feature; decider-test-change: veto — as scoped it does not match the code and spans two packages
- split suggested for a later plan: (a) pymodaq_utils only: add the two groups to OPTIONAL_ENTRYPOINT_GROUPS together with a pymodaq task that updates daq_utils.py:35 and the sync test; (b) FEATURE_FOLDERS/scaffold after hatch_build_plugins.py supports these features
- status: blocked — both decisioners veto as scoped; needs the human or a re-scoped task

## T-pymodaq_utils-027 BaseConfig docstring: migrations run before the backup, not after
- scope: pymodaq_utils/config.py   specialty: docs
- risk: low
- files: `packages/pymodaq_utils/src/pymodaq_utils/config.py` (BaseConfig docstring, "after a backup"; the docstring at :555 of `reset_to_template`-style returns, "None if no value was reset and no migration ran")
- finding: pr-review T-pymodaq_utils-024 r3 and T-025 review: docstring order disagrees with `_migrate`
- conditions: read `_migrate` and `load` first and state the order the code really has; if the code is the wrong one (migration must run after the backup, T-024 condition "backup, then migrations, then one warning"), stop and report instead of changing code; docstring text only, no code line changes; no reformat
- verdicts: owner-approved 2026-12-07 (docstring only)
- status: done — PR #67 open, awaiting the human: plan shows 0 approving decider(s), 2 needed

## T-pymodaq_utils-028 Test audit of packages/pymodaq_utils/tests (report only)
- scope: pymodaq_utils   specialty: test-audit
- risk: low (reads only)
- files: `packages/pymodaq_utils/tests/` (one test-agent per group of files if the folder is too large for one run; the report names the files it covered)
- conditions: report only, format in `.claude/agents/test-agent.md` (Findings / Commands run / Not checked); no test or product file changed, nothing deleted or skipped; pyqt6 backend only for timing and flakiness (rerun a suspect 3 times); coverage from `pytest --cov` for the package; a finding is a fact with evidence; any later deletion or weakening is its own task and goes to decider-test-change
- verdicts: owner-approved 2026-12-07 (pilot, read-only; decider-test-change decides any later deletion)
- status: done — audit report .agents/reports/pymodaq_utils/2026-12-07-test-audit-tests.md, 5 finding(s); no test changed, deletions need a task

## T-pymodaq_utils-029 Remove the assertion-free config_test.py::test_import
- scope: pymodaq_utils/tests   specialty: test-quality
- risk: low
- files: `packages/pymodaq_utils/tests/config_test.py` (test_import, lines 71-73)
- finding: audit `.agents/reports/pymodaq_utils/2026-12-07-test-audit-tests.md` (assertion-free)
- conditions: delete only test_import; first confirm with a grep that the same names are imported at the top of the file, so an import error still fails every test in the module; no other test touched; the specialist states in the commit message what the test checked and why that is still covered
- conditions added after round 1 (decider-test-change, 2026-12-08): (1) the import top of config_test.py names BaseConfig, Config, ConfigError, get_set_config_dir, get_set_local_dir but NOT `USER` nor `CONFIG_BASE_PATH`: for `USER` either add `assert pymodaq_utils.config.USER` to an existing test or state with evidence that config.py:818 covers it (CONFIG_BASE_PATH is covered: config_test.py:350 and conftest.py:48); (2) coverage of config.py before and after, attached, must not drop; (3) delete only test_import (lines 71-73); (4) the commit message says what the test checked and where that is still covered
- verdicts: decider-test-change: round 1 veto as the task stood ('approve once the conditions are met'); round 2 approve (conditional on the block as written; its three small additions are in the next line)
- round-2 additions: grep-confirm that ConfigError is imported at the top of config_test.py; the report names the coverage command and runs pyqt6 and pyside6; if `USER` is covered only through config.py:818, show that line executed in the coverage run, not just cite it
- status: done — PR #68 open, awaiting the human: a decider vetoed or blocked it in the plan; plan shows 0 approving decider(s), 2 needed; touches tests: packages/pymodaq_utils/tests/config_test.py

## T-pymodaq_utils-030 Make the two slow pymodaq_utils tests fast without weakening them
- scope: pymodaq_utils/tests   specialty: test-quality
- risk: low
- files: `packages/pymodaq_utils/tests/plugin_platforms_test.py::test_cli_fix_classifiers` (15-29 s), `packages/pymodaq_utils/tests/environment_test.py::TestPythonEnvironment::test_freeze` (12-14 s, real `pip freeze`, twice)
- finding: audit (slow, and flaky risk when a pip install runs at the same time)
- conditions: profile test_cli_fix_classifiers first and say where the time goes (the audit did not); keep every assertion and every code path covered, the change may only be a faster fixture, one `pip freeze` call shared or a stub of the subprocess; if the real `pip freeze` call is the point of the test, keep one real call and mark it slow instead of removing it; report the folder time before and after
- binding conditions (decider-test-change, 2026-12-08): test_freeze: no stub or mock of the `pip freeze` subprocess (it verifies two real runs agreeing) and both from_freeze() calls kept; allowed: `@pytest.mark.slow` only if profile.toml [checks] and pyproject register it AND CI runs it (a marker CI deselects counts as removing the test), or a faster real call by fixing a product-side cost (that product edit is its own task). test_cli_fix_classifiers: the profile must name the cost before any change; stub only that cost (e.g. a network or index lookup) and only if the `classifiers updated` and `Works on: Windows` assertions still go through the real fix path; do not weaken or reorder either. Attach a before/after coverage diff for plugin_tools/checks, platforms and environment (must not drop) and the folder time (baseline 51.98 s). Run both Qt bindings
- verdicts: decider-test-change: approve — conditional (its words: 'approve (conditional)'), conditions above; any diff comes back to it with its coverage diff before merge
- status: done — PR #69 open, awaiting the human: plan shows 1 approving decider(s), 2 needed; touches tests: packages/pymodaq_utils/tests/plugin_platforms_test.py

## T-pymodaq_utils-031 Tests for the 0%-covered modules (serialize and plugin_testing)
- scope: pymodaq_utils   specialty: test-quality
- risk: low (tests only)
- files: new tests under `packages/pymodaq_utils/tests/` for `serialize/serializer_legacy.py`, `serialize/utils.py`, `serialize/mysocket.py` (0%) and `plugin_testing.py` (0%); `packages.py` (24%) only if the diff stays <= 300 lines
- finding: audit (coverage gaps)
- conditions: tests that fail when the code is wrong (assert on behaviour, no import-only tests); no product file changed; if a module is dead code, report it instead of testing it; both Qt bindings; no network, no real sockets beyond localhost with a tmp port; <= 300 lines, else split per module
- verdicts: decider-test-change: approve — additive tests only
- status: done — PR #70 open, awaiting the human: plan shows 1 approving decider(s), 2 needed; touches tests: packages/pymodaq_utils/tests/plugin_testing_shim_test.py, packages/pymodaq_utils/tests/serialize_leg
