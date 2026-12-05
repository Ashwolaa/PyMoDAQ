verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq_utils-019 r1 (run 2026-12-05-merge-T-pymodaq_utils-019-r1)
branch: agent/pymodaq_utils/refactor/2026-12-05-reconcile-on-load (1 commit 7f40332ff), diff against dev_agent, 281 lines.

## Checks
1. Task match / drift: diff = BaseConfig reconcile (private helpers `_same_kind`, `_reconcile_with_template`,
   `_backup_config_file`, `_write_toml_atomically`, methods `_reconcile_file`, `_reconcile_files`), opt-in flag
   `_reconcile_on_load` False on BaseConfig, True on the four core Config classes (utils config.py:713,
   data config.py:11, gui config.py:11, pymodaq utils/config.py:66), new tests/config_schema_test.py. CacheConfig
   and its subclasses (ScanConfig, OptimizerConfig, DataMixerConfig) stay off. Only extra edit: one blank line in
   BaseConfig replaced by the flag (config.py:410), in the edited spot. `merge_gate.py lint`: LINT OK.
2. Correctness: reconcile runs inside the write lock before both files are read (config.py:549-550), so the
   in-memory config and the atexit save carry reconciled values (test_user_file_reconciled_and_backed_up checks
   save()). Backup before write; OSError on backup/write is caught and loading continues with a warning.
   Malformed TOML raises the same TomlDecodeError as before (load read the files anyway). Backup names
   sort lexicographically (fixed-width stamp), last 3 kept. Single file when user == system path. App
   writers (`gui/__init__.py:24,56,114`, `pymodaq/__init__.py:75`, tree_toml param_to_object) keep list types,
   so no reset loop on each start.
3. API: load/__call__/__getitem__/save signatures unchanged; all new names private. Behaviour change (intended):
   core config files are rewritten on load (retyped/list<->scalar keys reset, backup, one warning).
   save() pytest guard untouched. ConfigError raise sites unchanged; T-017 docstring stays true.
4. Tests: branch tests on branch code: tests/ 363 passed, 3 skipped. New file on dev_agent code: 7 failed,
   4 passed (the 4 are regression guards: missing keys, no drift no rewrite, permissions, off by default).
   All file tests use isolated_config_dir (tmp PYMODAQ_CONFIG_DIR); exact-value assertions, including
   scalar debug_level -> template list through GlobalConfig.__getitem__ and __call__. No existing test changed.
   config.py coverage (pymodaq_utils tests): 85% branch vs 81% dev_agent. Temp test file removed, git status clean.
   Qt bindings: not re-run (pymodaq_utils has no Qt tests); layering not re-run (no new cross-package import).
5. Docs: load docstring and helper docstrings match the code (backup name, last 3, system-only missing keys,
   atomic replace, one warning).

## Findings
none blocking.
- note packages/pymodaq_utils/src/pymodaq_utils/config.py:713: subclasses of pymodaq_utils Config inherit
  `_reconcile_on_load = True` (e.g. tests/config_test.py:38 CustomPymodaqConfig); an external plugin that
  subclasses Config instead of BaseConfig would be reconciled (unverified whether any does).
- note config.py:245 `_same_kind`: an int/float swap is not a retype (documented), so a float in an int key stays.

## Reviewer side effect
A `python -c "import pymodaq_utils.config"` run without PYMODAQ_CONFIG_DIR rewrote ~/.pymodaq/config/utils.toml
via the existing atexit save (mtime 20:20:02); no .bak was created, so no key was reset (content not diffed).

outside: packages/pymodaq_utils/src/pymodaq_utils/config.py:Config|subclass inherits reconcile | external plugins subclassing pymodaq_utils Config would be reconciled on load, unverified whether any exist

summary: Core configs (utils, data, gui, pymodaq) now reconcile their files with the template on load: retyped and list<->scalar keys reset to the template default after a timestamped backup (last 3 kept), one warning, atomic write; BaseConfig and plugin configs unchanged.
