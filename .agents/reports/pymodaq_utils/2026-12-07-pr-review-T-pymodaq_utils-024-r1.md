verdict: changes
public_api: yes
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq_utils-024 r1 (run 2026-12-07-merge-T-pymodaq_utils-024-r1)

Branch `agent/pymodaq_utils/refactor/2026-12-07-config-schema-version`, one commit f53fd156a, 2 files, 105+/12-.
`merge_gate.py lint`: LINT OK (117 changed lines, product files only, trailers present).

## Choices and why
- **Where the opt-in lives**: two new class attributes on `BaseConfig`, `config_schema_version` (default `None`) and
  `config_migrations` (default `{}`), and the load gate becomes exactly `_reconcile_on_load or config_schema_version
  is not None`, as the task conditions require. The alternative (a separate mixin or a registration call) was not
  taken; a class attribute matches how `_reconcile_on_load` already works and needs no new import for plugins.
- **Where the version is stored**: in the existing template snapshot `config/.template_snapshots/<name>.toml` as a
  `schema_version` key next to `template`, never in the user's toml (task condition, grill `config-reconcile`
  Direction). One snapshot per config, not one per version: the Direction rules out "versioned snapshots".
- **Missing version counts as 0**: a file loaded for the first time after a plugin opts in starts at version 0, so
  migration `0` is the first one to write. A reader could expect version 1 to be the first; it is not.
- **Migration form**: `{v: fn}`, `fn(config)` upgrades v to v+1, either in place or by returning a new dict. Versions
  with no entry are skipped silently. Chosen for brevity; a list of functions was possible but would forbid gaps.
- **Opting in also turns on the full reconcile** (type reset, missing keys added to the system file, untouched values
  following a new default), not only the migrations. This is what the Direction says ("plugin configs are not touched
  until a plugin declares `config_schema_version`"); the docstring says so. A plugin author might expect migrations only.
- **Failure handling**: a migration that raises leaves that file untouched, the error goes into the single load
  warning, and the version is not recorded so the next start retries. The snapshot (with version) is written only if
  every existing file was reconciled and written, stricter than the unversioned path (system file only).
- **Core configs untouched**: with `config_schema_version = None` the code paths and the snapshot format are the same
  as before (verified by reading `_reconcile_file` / `_reconcile_files`); `__init_subclass__` still does not inherit
  `_reconcile_on_load`. Signatures of `load`, `__call__`, `__getitem__`, `save` unchanged.
- **Left out**: the docs page (T-pymodaq_utils-025, waits for this merge), no README/legacy_to_current edit, no
  version downgrade handling (a stored version above the declared one is simply overwritten with the lower one; a
  later upgrade re-runs the migrations, unverified whether that matters for any plugin).
- **Plugin name collision**: no `config_schema_version` / `config_migrations` in `packages/` or the installed
  `pymodaq_plugins_mock` / `pymodaq_plugins_utils`; the wider scouted-plugin set is unverified (no local copy).

## Findings
1. packages/pymodaq_utils/src/pymodaq_utils/config.py:541 — data loss: a migration that edits in place and
   `return config` (natural pattern, allowed by the docstring "or returns the new dict") makes `result is config`,
   so `config.clear()` empties both and `update` adds nothing. Reproduced with branch code: user file became `{}`,
   system `level=3` reset to template `1` (backup kept). Fix: `if isinstance(result, dict) and result is not config:`
   and add a test with a migration that returns its argument.
2. packages/pymodaq_utils/src/pymodaq_utils/config.py:598-611 — migrations re-applied to an already migrated file:
   the version is one value for both files and is recorded only if all files succeed. If the user file migration
   raises (or the system file write fails with OSError, e.g. read-only system install), the other file is already
   written migrated, and the next start migrates it again from version 0. Reproduced: a `level *= 1000` migration
   with a user file lacking the key gave system level 3000, 3000000, 3000000000 over three starts; with 3 backups kept
   the original value is gone after the 4th start. Fix: record the version per file (e.g. `schema_version =
   {system = 1, user = 1}` or per-file keys in the snapshot, written after each successful file write), or migrate
   both in memory and write neither unless both succeed; add a test for "one file fails, the other is not migrated
   twice". The BaseConfig docstring ("the file is left unchanged ... next start retries") must then match.
3. packages/pymodaq_utils/src/pymodaq_utils/config.py:601-602 (unchanged prefix, now misleading) — the single warning
   opens with "values reset to the template default:" also when it lists `migration 0->1` or `<path> not migrated
   (...)`. Reword the opening (e.g. "was updated: ...") since the line is now built for both cases.
4. packages/pymodaq_utils/src/pymodaq_utils/config.py:619,623 — two new docstring lines are 160 and 139 chars, above
   the repo `line-length = 120` (pyproject.toml:29); rewrap these two lines only.

Verified OK: gate condition exact; no-version subclass byte-identical files and directory listing (test passes on
both dev_agent and branch code); T-019/T-020 tests unchanged; tests assert exact values. Branch test file run against
dev_agent code: 3 of 4 new tests fail (feature absent), 21 pass; against branch code 24 pass. Both Qt bindings:
unverified by me (handoff reports pyqt6 and pyside6 387 passed each; these tests use no Qt).

summary: Adds an opt-in `config_schema_version` / `config_migrations` on BaseConfig for plugin configs (version kept in the template snapshot), but a migration returning its argument wipes the file and a partial failure re-applies migrations on later starts, so it needs two fixes and their tests first.
