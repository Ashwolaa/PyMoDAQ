# T-pymodaq_utils-019 spec-refactor report (run 2026-12-05-run-T-pymodaq_utils-019)

Branch `agent/pymodaq_utils/refactor/2026-12-05-reconcile-on-load`, commit 6c0972bf0 (not pushed).
Base 1c12b709f. Diff: 5 files, +279 / -2 = 281 changed lines (cap 300).

## Changes
- `packages/pymodaq_utils/src/pymodaq_utils/config.py`
  - private module helpers: `_BACKUPS_KEPT = 3`, `_same_kind`, `_reconcile_with_template`, `_backup_config_file`,
    `_write_toml_atomically`.
  - `BaseConfig._reconcile_on_load = False` (private switch); `BaseConfig._reconcile_file`, `BaseConfig._reconcile_files`.
  - `BaseConfig.load`: when the switch is on, `_reconcile_files(system, user)` runs first, before the existing
    check_config / user-file creation / read-in lines, so `_config` and `_modified_config` (what the atexit save
    writes) hold reconciled values. Off: code path byte-identical to before. Docstring extended.
  - `Config` (utils): `_reconcile_on_load = True`.
- one line each: `pymodaq_data/config.py`, `pymodaq_gui/config.py`, `pymodaq/utils/config.py` Config: `_reconcile_on_load = True`.
- new `packages/pymodaq_utils/tests/config_schema_test.py` (11 tests).
- Signatures of load/__call__/__getitem__/save unchanged; save() pytest guard untouched; no public name added or
  removed. Raise conditions of `Config.__call__` unchanged, so the T-017 docstring needs no update.

## Behaviour (on)
- Files reconciled: the ones load() reads, i.e. `get_config_file(name, user=False)` and `(user=True)`
  (evidence: `load_system_config_and_update_from_user`). If they resolve to the same file (system folder fell back
  to home in `get_set_path`), it is reconciled once, as the system file.
- Type mismatch vs template value -> reset to the template value: retyped scalars, list->scalar (template default,
  NOT the first element, per grill Q2), scalar->list, section<->value. ints/floats interchangeable, bool strict.
  Keys unknown to the template kept (nothing deleted).
- Missing keys: added to the system file only (the user file holds overrides; same as before).
- Backup `<file>.<YYYYmmdd-HHMMSS-ffffff>.bak` (copy2) before a rewrite that resets a value; older than the last 3 deleted.
- Write: mkstemp in the same folder, permissions copied from the original, os.replace; temp removed on failure. No lock.
- One warning per load listing, per file, the reset keys and the backup path.
- File without drift: neither rewritten nor backed up (tested via mtime).
- OSError on backup/write (e.g. read-only /etc file): warning says "could not be updated", load continues with
  old values (no new raise). Missing-keys-only failure falls through to the unchanged legacy path (same raise as before).

## Defaults chosen (not settled by the grill, stated here)
- Missing keys alone: rewrite (atomic) without backup or warning, as before (non-destructive). Backup + warning
  only when a value is reset.
- scalar -> list resets to the template list (prototype wrapped it); grill Direction says "retyped keys reset".
- int <-> float not treated as a retype (TOML writes 1.0 users often type as 1).

## Tests (cd packages/pymodaq_utils && pytest, QT_QPA_PLATFORM=offscreen)
- before: pyqt6 354 passed 1 skipped; pyside6 354 passed 1 skipped.
- after:  pyqt6 365 passed 1 skipped; pyside6 365 passed 1 skipped.
- new tests: switch flags; retyped + list->scalar + scalar->list + section reset, others kept, backup == old file,
  exactly one warning naming the keys; missing keys system only; no-drift no rewrite/no backup; user file
  reconciled + backed up, system untouched, save() writes reconciled value; last 3 backups; permissions + no temp
  file; off by default; collapsed system/user file; unwritable file; acceptance: scalar `debug_level` with the real
  utils template read via `GlobalConfig()[name, 'general', 'debug_level']` and `GlobalConfig()(...)` == template list.
- mutation check: disabling the reconcile call makes 6/11 new tests fail.
- flake8 --select=E9,F63,F7,F82 packages/pymodaq_utils: 0; same on the 3 touched core files: 0.
- layering_test.py: 3 passed.
- smoke (not required): pymodaq_gui tests/utils/config_test.py + tree_toml_test.py 14 passed pyqt6 and pyside6;
  pymodaq tests/utils/config_test.py + plugin_configs_test.py 12 passed (pyqt6), all with a temp PYMODAQ_CONFIG_DIR + HOME.
- Coverage of config.py (--cov=pymodaq_utils, pyqt6): before 337 stmts / 63 miss = 81%; after 402 / 60 = 85%.
- Product writes checked (grep `config[...] =` in src): every value written keeps its template type (lists stay
  lists), so no key gets reset at every start.

## Findings outside the task
- `get_set_path` uses `mkdir()` without `parents=True`: with `PYMODAQ_CONFIG_DIR` set to a folder that does not
  exist, importing pymodaq_utils raises FileNotFoundError (seen while smoke testing). The prototype created the folder.
- Plugins subclassing `pymodaq_utils.config.Config` (not BaseConfig) would inherit `_reconcile_on_load = True`; none
  in this repo except the test-only `CustomPymodaqConfig` (no drift, passes). Unverified for external plugins.
- Advisory: ruff format not run on config.py (existing file is not ruff-formatted; rule 5).
