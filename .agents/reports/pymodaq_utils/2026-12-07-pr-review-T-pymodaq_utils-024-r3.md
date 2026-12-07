verdict: approve
public_api: yes
behaviour_change: no
fails_without_fix: yes

# PR review T-pymodaq_utils-024 r3 (run 2026-12-07-merge-T-pymodaq_utils-024-r3)

Branch `agent/pymodaq_utils/refactor/2026-12-07-config-schema-version`, commits f582144cd, 5260950ba, 34c648be8
(r3 delta = 34c648be8: 25+/8-), 2 files, 190+/18- against dev_agent. `merge_gate.py lint`: LINT OK (208 changed
lines, product files only, trailers present). flake8 blocking: 0. No new line over 120 chars (the two long lines
in config.py, 380 and 738, are unchanged code).

## Previous findings (r2)
1. Snapshot not updated when both files are absent and the version rises: FIXED, `progress` now iterates over
   `files` (config.py:627). Since `all_ok` is True when `results` is empty, both roles reach the new version and the
   snapshot is written. New test `test_version_bump_recorded_when_both_files_were_deleted` fails on 5260950ba (r2
   code), passes on 34c648be8.
2. "that file is left unchanged": FIXED, class docstring (config.py:428-431) now says the failing file keeps its
   version, is not rewritten by the reconcile, and that `check_config` may still add missing keys to the system file
   (verified in `load()`).
3. `_reconcile_file` / `_reconcile_files` docstrings: FIXED (False on a raising migration, warning lists migrations,
   snapshot rewritten when the version rises). Wording nit, non-blocking: "None if no value was reset or a migration
   ran" (config.py:555) means "None if neither a value was reset nor a migration ran"; the code returns a message
   when a migration ran.
4. 125-char test line: FIXED (comment moved to its own line, config_schema_test.py:331).

## Choices and why
- **Where the opt-in lives**: two class attributes on `BaseConfig`, `config_schema_version` (default `None`) and
  `config_migrations` (default `{}`); the load gate is exactly `_reconcile_on_load or config_schema_version is not
  None` (task condition). A mixin or a registration call was possible; a class attribute matches how
  `_reconcile_on_load` already works and needs no extra import for plugins.
- **Where the version is stored**: in the existing snapshot `config/.template_snapshots/<name>.toml` as
  `schema_version` (next to `template`), never in the user's toml (task condition, grill `config-reconcile`
  Direction). One snapshot per config, not one per version (Direction: no versioned snapshots).
- **Per-file version**: when the system and user files end at different versions the snapshot also holds
  `file_versions = {system = n, user = m}` and `schema_version` is their minimum; the table disappears once both
  agree. Chosen over "migrate both in memory, write neither unless both succeed", so a read-only system file does not
  block the user file forever. When `file_versions` is present, `schema_version` alone is not authoritative.
- **Absent files**: a file that does not exist yet is recorded at the declared version when every existing file
  succeeded (it is created by `load()` from the current template), so fresh files are never migrated (r3 fix). If
  another file failed, the absent one keeps the old version (conservative; unverified whether this matters in
  practice).
- **Missing version counts as 0**: the first load after opting in runs migration `0` first, not `1`.
- **Migration form**: `{v: fn}`, `fn(config)` upgrades v to v+1, in place or by returning a new dict (returning the
  same dict is safe). Versions without an entry are skipped silently; a list would forbid gaps.
- **Migrations run on both files**: the user file holds only overrides, so a migration must tolerate missing keys
  (the test helper `rename_name` checks first). A migration that raises on a sparse user file leaves that file
  unmigrated and warns at every start. Plugin authors could expect migrations to see a complete config; this belongs
  in the docs page T-pymodaq_utils-025.
- **Opting in also turns on the full reconcile** (type reset, missing keys added to the system file, untouched
  values following a new default), as the Direction says; a plugin author might expect migrations only.
- **Failure handling**: a migration that raises or a file that cannot be written keeps that file's version, so the
  next start retries only that file; `load()` still runs the legacy `check_config` fill-in afterwards (pre-existing
  behaviour, now stated in the docstring).
- **Core configs untouched**: with `config_schema_version = None` the snapshot keeps its old format and write
  condition (verified in `_reconcile_files`); `__init_subclass__` still does not inherit `_reconcile_on_load`;
  signatures of `load`, `__call__`, `__getitem__`, `save` unchanged. The shared warning text changed to
  "did not match its template and was updated" (core configs too); nothing in packages/ or docs/ matched the old text
  (checked in r2).
- **Left out**: the docs page (T-pymodaq_utils-025), no README/legacy_to_current edit, no downgrade handling (a
  stored version above the declared one is overwritten with the lower one).
- **Name collision**: none in `packages/` (grep in r2); scouted plugins outside the repo unverified (no local copy).

## Findings
None blocking.
- nit: packages/pymodaq_utils/src/pymodaq_utils/config.py:555 — "(None if no value was reset or a migration ran)"
  reads ambiguously; "None if no value was reset and no migration ran" would be exact.

Tests: branch test file vs dev_agent code: 7 failed (all new schema tests), 21 passed; vs r2 code (5260950ba): 1
failed (the new r3 test), 27 passed; vs branch code with config_test.py: 68 passed. Both Qt bindings: unverified
by me (these tests use no Qt; the specialist reports pyqt6 and pyside6 391 passed). Temp test file removed,
`git status` clean.

summary: Adds an opt-in `config_schema_version` / `config_migrations` on BaseConfig so plugin configs can migrate their files, with per-file versions kept in the template snapshot; all r2 findings are fixed and the new test fails without the fix.
