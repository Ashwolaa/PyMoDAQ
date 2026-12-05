verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq_utils-020 r1 (merge run 2026-12-05-merge-T-pymodaq_utils-020-r1)
branch: agent/pymodaq_utils/refactor/2026-12-05-reconcile-on-load-2 (1 commit b2cfced82), 190 changed lines, config.py + config_schema_test.py only

## Checks run
- `merge_gate.py lint`: LINT OK (190 lines, product files only, trailers present).
- Branch test file run against dev_agent code (copied as config_schema_review_tmp_test.py, deleted after, git status clean): 6 failed / 13 passed. Failing: both guard params, first snapshot, snapshot on creation, untouched defaults, snapshot only on change. Passing on dev_agent as expected: all 12 T-019 tests, snapshot_kept_when_system_file_cannot_be_updated (trivially, no snapshot), plugin_style_subclass (non-regression guard).
- Branch code (git archive to a temp dir, PYTHONPATH, module path checked): config_schema_test.py + config_test.py 55 passed.
- toml round-trip of every core template (utils, data, gui, pymodaq) through `dict(template=...)`: exact, so `previous != template` cannot always be true and rewrite the snapshot on every load.

## Task match and drift
- Snapshot + untouched-defaults + pytest guard match the task and the owner's correction note (plan lines 3-8: guard on reconcile, "skip" chosen and stated in the commit message). `save()` change only moves its check into `_write_refused_under_pytest` (config.py:400, 621): same message, same result on OSError/ValueError (refused).
- `config_schema_version` + migrations + docs page are not in this branch: split allowed by the plan conditions, remainder filed (findings key `config.py:config_schema_version|T-020 split remainder`). Plan status must say T-020 is partly done, not close it.
- No untouched lines reformatted; no README/legacy_to_current edits; no Qt; layering not affected (no new imports).

## Plan conditions (verified in code)
- Snapshot only rewritten when template changed and system file up to date: config.py:569; test :239, :247.
- Untouched = system value equals the old snapshot value and the default changed: config.py:273 (chained `==`/`!=`); user file gets `previous=None` (never untouched).
- No snapshot -> no default changes, snapshot only written: `previous` None -> `{}` in `_reconcile_with_template`; test :207.
- Subclass without reconcile byte-identical, no snapshot: `_reconcile_files` is only called when `_reconcile_on_load`; test :261 (uses reconcile=False since `config_schema_version` does not exist yet).
- Backup + one warning + atomic write: untouched updates go into `reset`, so the existing backup/warning/atomic path applies; test :221 checks backup and key in log.
- T-019 tests not weakened: diff is additions only.

## Findings (non-blocking, no change required)
- packages/pymodaq_utils/tests/config_schema_test.py:235 checks the key is in the log but not that there is exactly one warning (T-019 test :51 covers single message for the retype path).
- packages/pymodaq_utils/src/pymodaq_utils/config.py:289 docstring "(same permissions)" now holds only when the target exists (new snapshot file gets mkstemp's 0600); harmless.

Outside items already filed by the specialist (not repeated): load() writes outside PYMODAQ_CONFIG_DIR under pytest; "Not reconciling" warning noise in downstream suites.

summary: Core configs now keep a template snapshot so untouched system values follow changed template defaults (backup + one warning), and reconcile is skipped under pytest outside PYMODAQ_CONFIG_DIR; migrations and docs follow in a separate PR.
