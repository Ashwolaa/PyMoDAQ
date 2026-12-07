verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq_utils-025 r2 (branch agent/pymodaq_utils/docs/2026-12-07)

## Choices and why

- **Placement.** This adds a new page, `docs/src/developer_folder/config_versioning.rst`. Its toctree entry goes in the
  "Writing plugins & extensions" section of `docs/src/developer.rst`, after `make_component_leco_available` and before
  the tutorials. The task block names this folder and this toctree. The page could have gone in the user page
  `user_folder/configuration.rst` instead. It did not, because the readers are plugin authors: they write the
  `BaseConfig` subclass and its migrations, not end users.
- **Scope of the page.** The page covers only what T-024 (merged) added: `config_schema_version`, `config_migrations`,
  where the version is stored, what happens when a migration fails, and how to test under pytest. It also describes the
  path a plugin gets without opting in (`check_config`) and says that `_reconcile_on_load` is not inherited, so a
  reader can see what opting in changes. Plugin authors are not meant to set the private `_reconcile_on_load`, so the
  page gives it only one sentence.
- **Example.** The example migration renames a key inside a section. It is written defensively (`config.get`, `in`,
  `isinstance`) because the user file is sparse. A migration written as `config['camera']['timeout']` raises
  `KeyError` on that file, and the file is then retried at every start. This is the page's main practical advice. The
  migration is registered under key `0` because a file with no stored version counts as version 0
  (`config.py:598`, `snapshot.get('schema_version', 0)`).
- **Facts the page states.** The code fixes these, not the page: the last 3 backups are kept (`_BACKUPS_KEPT = 3`);
  ints and floats count as the same type, booleans do not (`_same_kind`); missing keys are added to the system file
  only; the version is stored in `.template_snapshots/<name>.toml` (under `schema_version` / `file_versions`), never in
  the user toml; under pytest nothing is reconciled unless both files are under `PYMODAQ_CONFIG_DIR`; a file that
  failed keeps its version and is retried, a file that succeeded is not run again. I checked each one against
  `dev_agent` code (config.py:242-248, 536-663).
- **Failed migration wording (rework after r1).** The page now says that the reconcile does not rewrite the file, and
  that `load` then still runs `check_config`, which can add missing template keys to the system file. This matches
  `load()` at config.py:653-663 and the `BaseConfig` docstring at config.py:430-431.
- **Left out.** As the task conditions require, the change does not touch `legacy_to_current.rst` or `README.rst`.
  Private helpers are not documented, apart from naming `_reconcile_files` as the place to read.
- **What a reader could wrongly expect.** A reader might expect the version to be a key in their toml, or that
  migrations see the template defaults. The page says that neither is the case.

## Previous report (r1)

1. config_versioning.rst:81-82, leftover "(unverified ...)" note: fixed. The note is removed and the sentence about a
   new installation is now a plain statement.
2. config_versioning.rst:76, "left untouched": fixed. The page now reads "not rewritten by the reconcile" and adds
   that `check_config` can still change the system file afterwards. Verified at config.py:655-663.

## Checks

- `merge_gate.py lint`: LINT OK, 112 changed lines, product files only, trailers present.
- Drift: none. The diff changes two files and only adds lines (one toctree line, one new page). It changes no product
  code.
- Behaviour and API: docs only.
- Tests: n/a (docs task).
- RST: the page parses with docutils with no warning other than Sphinx roles. I did not run a full Sphinx build
  (unverified).
- Cosmetic, not a finding: line 76 of the page is wrapped longer than the other lines, which are wrapped at about
  120 characters. RST renders it the same.

## Findings

None.

summary: Adds a developer page on versioning a plugin config template (config_schema_version, config_migrations), with the two wording issues from review r1 fixed.
