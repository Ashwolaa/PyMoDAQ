verdict: changes
public_api: no
behaviour_change: no
fails_without_fix: n/a

## Choices and why
- Where: only three docstrings in `packages/pymodaq_utils/src/pymodaq_utils/config.py` change (`BaseConfig` attribute `config_migrations`, `BaseConfig._reconcile_file`, `BaseConfig.load`). The task block names exactly these places. No code line changes (checked in `git diff dev_agent...<branch>`, 6+/5- lines, all inside docstrings).
- Direction of the fix: the docstrings are changed to match the code, not the other way round. The code in `_reconcile_file` loads the toml, runs `_migrate` on the in-memory dict, reconciles with the template, then calls `_backup_config_file(path)` (a `shutil.copy2` of the file still on disk, so the copy holds the unmigrated content), then `_write_toml_atomically`. The task's condition said to stop and report if the code was the wrong side; the specialist kept the code order. This is fine because the backup still holds the pre-migration file, which is what a backup is for. The T-024 wording "backup, then migrations" describes what reaches the disk, not the in-memory order. That reading is mine; I could not check the T-024 intent beyond the task block.
- Format: the specialist added the new text to the existing lines instead of re-wrapping the paragraphs. This avoids touching neighbouring lines (hard rule 5), but three lines now go past the repo's 120-column width (see findings).
- Left out: the untouched `load` sentence "reset to the template default after a `.bak` copy" stays. It is still correct about what reaches the disk.
- What a reader could get wrong: "migrations run before the backup" does not mean the backup holds migrated data. The new text says so explicitly ("the copy holds the unmigrated content").

## Findings
1. packages/pymodaq_utils/src/pymodaq_utils/config.py:427: line is 172 characters long. The rest of the docstring is wrapped at 120 or less (`[tool.ruff] line-length = 120`). Re-wrap only the lines of this `config_migrations` paragraph so that each stays at 120 or less.
2. packages/pymodaq_utils/src/pymodaq_utils/config.py:646-647: lines are 121 and 122 characters long, same problem. Re-wrap these two lines of the `load` docstring.
3. packages/pymodaq_utils/src/pymodaq_utils/config.py:554-556: the claims "backed up ... if a value was reset or a migration ran" and "None if no value was reset and no migration ran" are wrong in one case. If a migration runs but leaves the dict unchanged and nothing else changes, then `config == original` returns `(None, True)` with no backup. Suggested wording: "if the file changed and a value was reset or a migration ran" / "None if the file did not change, or if it changed without a reset or migration". Another option is to state the `config == original` short-circuit explicitly.

Other checks:
- merge_gate lint: `LINT OK` (11 changed lines, product files only, trailers present).
- Branch: one commit, 30afde256.
- Scope: docs task, no behaviour change, no public name, signature or default touched.
- No test needed (docstring only). `git status` was clean.

summary: Docstrings of BaseConfig, _reconcile_file and load now state the real order (migrations in memory, then a backup of the unmigrated file, then the atomic rewrite); three over-long lines and one edge case (a no-op migration leaves no backup and no warning) still need fixing.
