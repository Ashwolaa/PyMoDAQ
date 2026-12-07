verdict: changes
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq_utils-025 r1 (branch agent/pymodaq_utils/docs/2026-12-07)

## Choices and why

- **Placement.** The page is new, `docs/src/developer_folder/config_versioning.rst`, and its toctree entry goes in the
  "Writing plugins & extensions" section of `docs/src/developer.rst`, after `make_component_leco_available` and before
  the tutorials. The task block names this folder and this hand-written toctree. The other option was the user page
  `user_folder/configuration.rst`. It was not used because the readers are plugin authors, who write the `BaseConfig`
  subclass and its migrations, not end users.
- **Scope of the page.** The page covers only what T-024 (PR #65, merged) added: `config_schema_version`,
  `config_migrations`, where the version is stored, failure handling, and the pytest isolation. It also describes the
  existing non-opt-in path (`check_config`) and the rule that `_reconcile_on_load` is not inherited (from T-023), so a
  reader can tell what changes when a plugin opts in. It does not explain the core configs' own reconcile beyond one
  sentence, because plugin authors cannot set `_reconcile_on_load` without going through the private name.
- **Example.** The example migration renames a key in a section, and it is written defensively (`config.get`, `in`,
  `isinstance`). This is the main practical advice of the page. The user file is sparse, so a migration written as
  `config['camera']['timeout']` raises `KeyError`, and that file is then retried at every start. The example
  registers its migration under key `0` because a file with no stored version counts as version 0
  (`config.py:598`, `snapshot.get('schema_version', 0)`).
- **Stated facts and their source in the code.** These are fixed by the code, not chosen by the page: last 3
  backups (`_BACKUPS_KEPT = 3`, config.py:242); ints and floats count as the same type, booleans do not
  (`_same_kind`); missing keys are added to the system file only; the version lives in
  `.template_snapshots/<name>.toml` under `schema_version` / `file_versions` and never in the user toml;
  under pytest nothing is reconciled unless both files are under `PYMODAQ_CONFIG_DIR` (config.py:586-591). I checked
  each one against `dev_agent` code.
- **Left out.** The page does not change `legacy_to_current.rst` or `README.rst`, as the task conditions require. It
  does not document the private helpers beyond naming `_reconcile_files` as the place to read.
- **What a reader could wrongly expect.** A reader might expect the version to be a key in their toml (the page says
  it is not), or that migrations see the template defaults (the page says they do not: the reconcile runs after them).
  The page currently also says the system file is "left untouched" when a migration fails, which is not fully true
  (finding 2).

## Checks

- `merge_gate.py lint`: LINT OK, 110 changed lines, product files only, trailers present.
- Drift: none. Two files, additions only. No product code, no edits to untouched lines.
- Behaviour/API: docs only, no code change.
- Tests: n/a (docs task).
- RST: the page parses with docutils with no warning. The label `_config_versioning` is unique under `docs/src`.
  I did not run a full Sphinx build (unverified). `:class:` resolves through `docs/src/api/utility_api/config.rst`
  (automodule pymodaq_utils.config).
- Previous report: none.

## Findings

1. docs/src/developer_folder/config_versioning.rst:81-82 — the line "(unverified: this is read from
   `_reconcile_files` and not tested here)" is an agent working note left in user-facing docs, and it is wrong. The
   case is tested by `packages/pymodaq_utils/tests/config_schema_test.py:346`
   (`test_version_bump_recorded_when_both_files_were_deleted`, whose assert comment reads "fresh files must not be
   migrated next start"). Change: delete the parenthetical and keep the sentence as a plain statement.
2. docs/src/developer_folder/config_versioning.rst:76 — "that file is left untouched" is not accurate for the
   system file. After a failed migration, `load()` still runs `check_config` and rewrites the system file when
   template keys are missing (`config.py:661-663`). The `BaseConfig` docstring (`config.py:430-431`) says so. Change:
   e.g. "that file is not rewritten by the reconcile (for the system file, missing template keys can still be added
   by `check_config`)". Optionally add to the "Also keep in mind" list that a retried migration may then find those
   template keys already present in the system file.

summary: Adds a developer page on versioning a plugin config template (config_schema_version, config_migrations). Two wording fixes are needed before merge: remove a leftover "unverified" note and correct the claim that a failed migration leaves the system file untouched.
