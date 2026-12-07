verdict: changes
public_api: yes
behaviour_change: no
fails_without_fix: yes

# PR review T-pymodaq_utils-024 r2 (run 2026-12-07-merge-T-pymodaq_utils-024-r2)

Branch `agent/pymodaq_utils/refactor/2026-12-07-config-schema-version`, commits e0ebccf06 + 6356422cc, 2 files,
169+/14-. `merge_gate.py lint`: LINT OK (183 changed lines, product files only, trailers present).

## Previous findings (r1)
1. Migration returning its argument wiped the file: FIXED (`result is not config`, config.py:544), test
   `test_migration_returning_its_argument_keeps_the_content` fails on e0ebccf06, passes on 6356422cc.
2. Migrations re-applied after a partial failure: FIXED for the reported case (per-file version in the snapshot,
   `file_versions`), test `test_one_file_failing_is_retried_alone_and_the_other_not_migrated_twice` fails on
   e0ebccf06, passes now. A remaining case of the same kind is finding 1 below.
3. Warning prefix: FIXED ("did not match its template and was updated: ..."), test added. This also changes the
   warning text for the core configs; nothing in packages/ or docs/ matches the old text (grep).
4. Docstring lines >120: FIXED in config.py. One new test line is 125 chars (finding 4, minor).

## Choices and why
- **Where the opt-in lives**: two class attributes on `BaseConfig`, `config_schema_version` (default `None`) and
  `config_migrations` (default `{}`); the load gate is exactly `_reconcile_on_load or config_schema_version is not
  None` (task condition). A mixin or a registration call was possible; a class attribute matches how
  `_reconcile_on_load` works and needs no import for plugins.
- **Where the version is stored**: in the existing snapshot `config/.template_snapshots/<name>.toml` as
  `schema_version` (next to `template`), never in the user's toml (task condition, grill `config-reconcile` Direction).
  One snapshot per config, not one per version (Direction: no versioned snapshots).
- **Per-file version (new in r2)**: when the system and user files end at different versions the snapshot also
  holds `file_versions = {system = n, user = m}` and `schema_version` is their minimum; the table disappears once
  both agree. Chosen over "migrate both in memory, write neither unless both succeed" (the other fix r1 proposed),
  so a read-only system file does not block the user file forever. A reader could expect `schema_version` alone to
  be authoritative; when `file_versions` is present it is not.
- **Missing version counts as 0**: the first load after opting in runs migration `0` first, not `1`.
- **Migration form**: `{v: fn}`, `fn(config)` upgrades v to v+1, in place or by returning a new dict (returning the
  same dict is now safe). Versions without an entry are skipped silently; a list would forbid gaps.
- **Opting in also turns on the full reconcile** (type reset, missing keys added to the system file, untouched
  values following a new default), as the Direction says; a plugin author might expect migrations only.
- **Failure handling**: a migration that raises or a file that cannot be written leaves that file's version where
  it was, so the next start retries only that file. Note that `load()` still runs the legacy `check_config` fill-in
  afterwards, which adds missing template keys to the system file even when its migration failed (pre-existing
  behaviour; the failing-migration test writes a complete file to keep it idle).
- **Core configs untouched**: with `config_schema_version = None` the snapshot keeps its old format and write
  condition (verified in `_reconcile_files`); `__init_subclass__` still does not inherit `_reconcile_on_load`;
  signatures of `load`, `__call__`, `__getitem__`, `save` unchanged.
- **Left out**: the docs page (T-pymodaq_utils-025), no README/legacy_to_current edit, no downgrade handling (a stored
  version above the declared one is overwritten with the lower one).
- **Name collision**: none in `packages/` (grep); scouted plugins outside the repo unverified (no local copy).

## Findings
1. packages/pymodaq_utils/src/pymodaq_utils/config.py:622-623 — `progress` only looks at files in `results`, so when
   both files are absent, the template is unchanged and the declared version went up, the snapshot is not updated;
   `load()` then creates the files from the current template but the snapshot keeps the old version, and the next
   start migrates the fresh files. Reproduced on branch code (start 1 at v1, both files deleted, start 2 with v2:
   fresh `level=1`, snapshot still `schema_version=1`; start 3: `level=10`). Fix: compute progress over `files`
   (`for path in files`), and add a test for "files deleted + version bump, template unchanged".
2. packages/pymodaq_utils/src/pymodaq_utils/config.py:429-430 — "that file is left unchanged" is not true for the
   system file: `load()` runs `check_config` after the reconcile and writes missing template keys into the
   unmigrated file. Reword (e.g. "that file is not migrated (load still adds missing template keys)").
3. packages/pymodaq_utils/src/pymodaq_utils/config.py:553-554 and 579 — the unchanged docstrings of the changed
   `_reconcile_file` / `_reconcile_files` are now incomplete: False is also returned when a migration raised, the
   warning text also lists migrations, and the snapshot is also rewritten when a file's version advances. Update.
4. packages/pymodaq_utils/tests/config_schema_test.py:331 — new line is 125 chars (> line-length 120); shorten the
   comment.

Tests: branch test file vs dev_agent code: 6 failed (all new tests), 21 passed; vs e0ebccf06: 3 failed (the r1
fixes); vs branch code with config_test.py: 67 passed. Both Qt bindings: unverified (these tests use no Qt).
Temp test file removed, `git status` clean.

summary: Adds an opt-in `config_schema_version` / `config_migrations` on BaseConfig for plugin configs with per-file versions kept in the template snapshot; the r1 data-loss bugs are fixed, but deleting both files before a version bump still leads to migrating fresh files, and three docstrings need updating.
