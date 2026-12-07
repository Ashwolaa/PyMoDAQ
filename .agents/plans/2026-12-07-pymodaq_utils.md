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
- status: done — PR #63 open, awaiting the human: touches tests: packages/pymodaq_utils/tests/config_test.py

## T-pymodaq_utils-023 Reconcile on load only for the four core Config classes
- scope: pymodaq_utils/config.py   specialty: refactor
- risk: medium (user files; behaviour only returns to pre-#50 for plugins)
- files: `packages/pymodaq_utils/src/pymodaq_utils/config.py:746` (Config._reconcile_on_load, e.g. __init_subclass__ resetting the flag unless the subclass sets it), `packages/pymodaq_utils/tests/config_schema_test.py` (additions)
- finding: config.py:_reconcile_on_load|inherited by Config subclasses; packages/pymodaq_utils/src/pymodaq_utils/config.py:Config|subclass inherits reconcile
- depends on: T-pymodaq_utils-022 merged
- conditions: key on "set in the class's own body", not a hard-coded class list (layering); the four core classes (utils:746, pymodaq_data/config.py:11, pymodaq_gui/config.py:11, pymodaq/utils/config.py:66) stay on; config_schema_test.py:46-48 pass unchanged; no config_test.py test using CustomPymodaqConfig may rely on reconcile; new plugin-style subclass test must fail on the old code (mutation evidence); config.py coverage not lower; no config_schema_version here (T-024); no get_set_path change
- verdicts: decider-compat-risk: approve — bug real, grill forbids it, private flag; decider-test-change: approve (round 2) — additive tests with binding conditions (round 1 veto asked for evidence only needed for deletions)
- status: done — PR #64 open, awaiting the human: registry risk is medium; plan risk is medium; touches tests: packages/pymodaq_utils/tests/config_schema_test.py

## T-pymodaq_utils-024 config_schema_version + migrations + plugin opt-in
- scope: pymodaq_utils/config.py   specialty: refactor
- risk: high (new public API, user data)
- extra_rounds: 1  (owner, 2026-12-07: four small precise findings in the r2 review)
- files: `packages/pymodaq_utils/src/pymodaq_utils/config.py` (BaseConfig docstring :412-423, gate at :590), `packages/pymodaq_utils/tests/config_schema_test.py` (additions)
- finding: config.py:config_schema_version|T-020 split remainder
- depends on: T-pymodaq_utils-023 merged
- conditions: gate exactly `_reconcile_on_load or config_schema_version is not None`; a plugin-style subclass without a version stays byte-identical (compare file bytes and directory listing before/after load()); backup, then migrations, then one warning, atomic write; version stored in the snapshot under config/.template_snapshots, never as a key in the user's toml; no versioned snapshot, no warn-only; before building grep scouted plugins for config_schema_version / migrations names and veto on collision; signatures of load/__call__/__getitem__/save unchanged; tests: migration runs, migration fails, backup + single warning, no-version subclass; do not weaken T-019/T-020 tests; <=300 lines else split migrations / opt-in; no legacy_to_current/README by hand; both Qt bindings; fork only
- verdicts: decider-compat-risk: approve — opt-in, nothing removed, conditions; decider-test-change: approve — additive, conditions
- status: blocked — review: owner granted one more round (extra_rounds: 1) for the 4 r2 findings: config.py:622 loop over files not results (+test), docstrings 429-430, 553-554, 579, config_schema_test.py:331 over 120 chars

## T-pymodaq_utils-025 Docs page: versioning a plugin config template
- scope: docs   specialty: docs
- risk: low
- files: new page under `docs/src/developer_folder/`, entry in the hand-written toctree `docs/src/developer.rst`
- finding: config.py:config_schema_version|T-020 split remainder (docs part)
- depends on: T-pymodaq_utils-024 merged (document only names that exist then); may be folded into T-024 if the combined diff stays <=300 lines
- conditions: no edit of legacy_to_current.rst or README.rst
- verdicts: decider-compat-risk: approve — docs only, after T-024; decider-triage (2nd): veto — documents an API that does not exist yet (timing, not the idea). Both agree it must wait for T-024.
- status: blocked — waiting on T-pymodaq_utils-024 (re-propose after it merges)

## T-pymodaq_utils-026 Entry-point groups pymodaq.h5_representations / pymodaq.h5_semantics in plugin_tools
- scope: pymodaq_utils/plugin_tools (+ pymodaq daq_utils)   specialty: refactor
- risk: medium (runtime change for external packages)
- files: `plugin_tools/checks.py:47`, `plugin_tools/rules.py:80-85`, `packages/pymodaq/src/pymodaq/utils/daq_utils.py:35`, `packages/pymodaq/tests/utils/entrypoint_groups_sync_test.py`
- finding: pymodaq_utils:h5-entrypoint-groups-unchecked
- verdicts: decider-compat-risk: veto — adding the groups to checks.py alone fails entrypoint_groups_sync_test (daq_utils.PLUGIN_ENTRYPOINT_GROUPS must match), editing daq_utils changes get_plugin_packages()/register_plugin_configs() at runtime (pymodaq scope), and FEATURE_FOLDERS hints would be wrong since hatch_build_plugins.py has no such feature; decider-test-change: veto — as scoped it does not match the code and spans two packages
- split suggested for a later plan: (a) pymodaq_utils only: add the two groups to OPTIONAL_ENTRYPOINT_GROUPS together with a pymodaq task that updates daq_utils.py:35 and the sync test; (b) FEATURE_FOLDERS/scaffold after hatch_build_plugins.py supports these features
- status: blocked — both decisioners veto as scoped; needs the human or a re-scoped task
