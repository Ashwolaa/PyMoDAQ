# Handoff: pymodaq_utils — 2026-12-05 (/optimize-run T-020, did not start)

## Done
- Nothing for T-pymodaq_utils-020: `task.py start` refused, no branch, no specialist, no run id.
- Earlier: T-017 PR #42, T-018 PR #44, T-019 PR #50 merged; T-021 PR #45 open, awaiting the human.

## Open findings (ranked)
1. `task.py:216-222` start: the default branch `agent/pymodaq_utils/refactor/2026-12-05` and its title fallback
   `...-reconcile-on-load` both belong to T-019 (merged, local + origin); `start` has no `--branch`, so the
   "pick another name by hand" message cannot be followed through the script (filed, kind run). [risk: low]
2. `config.py` get_set_path: mkdir() without parents=True, missing PYMODAQ_CONFIG_DIR -> FileNotFoundError (filed). [risk: low]
3. `config.py` Config subclass inherits `_reconcile_on_load` = on: plugins subclassing core Config reconcile too (filed). [risk: medium]
4. pymodaq_data/gui/pymodaq suites reconcile the real ~/.pymodaq since #50 (filed; now part of T-020 per the
   owner's correction note). [risk: medium]
5. `config.py:114-121` PermissionError fallback untested (filed). [risk: low]
6. `--cov=pymodaq_utils.config` fails at collection; use `--cov=pymodaq_utils`. [risk: low]
7. extension_loading_test test_load[Sequencer] flaky under pyside6 (filed). [risk: low]

## Blocked
- T-020 stays `approved`: blocked only by the branch-name collision above (tooling, not the task).

## Next step
Owner picks one: (a) delete the merged T-019 branch (local + origin
`agent/pymodaq_utils/refactor/2026-12-05-reconcile-on-load`), or (b) a tool task adding a numeric suffix
(`-2`) / `--branch` to `task.py start`; or simply rerun tomorrow (date in the branch name changes).
Then `/optimize-run T-pymodaq_utils-020` (correction note at the top of the plan applies: pytest guard in reconcile).

## Evidence
- `task.py start --task-id T-pymodaq_utils-020 --plan .agents/plans/2026-12-05-pymodaq_utils.md` ->
  "agent/pymodaq_utils/refactor/2026-12-05-reconcile-on-load exists too: pick another name by hand".
- `git merge-base --is-ancestor origin/agent/.../2026-12-05-reconcile-on-load dev_agent` -> merged.
