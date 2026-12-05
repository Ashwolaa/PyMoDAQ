verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq_utils-021 r1 (run 2026-12-05-merge-T-pymodaq_utils-021-r1)
Branch agent/pymodaq_utils/refactor/2026-12-05 (commit 2042bf02e), diff vs dev_agent: 2 files, +15/-5.

## Checks
1. Task match / drift: OK. scaffold.py:46 and :195 add `from pymodaq.control_modules.thread_commands import ThreadStatus`
   to the MOVE and VIEWER template strings; scaffold.py:147,160,171,178,298 emit
   `ThreadCommand(ThreadStatus.UPDATE_STATUS, 'Some info you want to log')` (plain string, not list). No other line
   touched, no reformatting. `merge_gate.py lint`: LINT OK, 20 changed lines, product files only, trailers present.
2. Correctness: the change is template text only (never imported by pymodaq_utils). The receiver
   packages/pymodaq/src/pymodaq/control_modules/utils.py:429 handles `ThreadStatus.UPDATE_STATUS` with
   `self.update_status(status.attribute)`, so a plain string is the right payload; the legacy 'Update_Status' branch
   (:422, list payload) is kept for existing plugins. Same pattern as daq_viewer.py:1103 and move_utility_classes.py:854.
   No remaining 'Update_Status' in pymodaq_utils outside scaffold.py.
3. Behaviour / API: no public name, signature or default changed. behaviour_change=yes only because the generated
   plugin file text changes (new import line, enum emit); create_instrument/main unchanged.
   Oldest-pymodaq/enum condition: verified. `git log -S "UPDATE_STATUS = 'update_status'"` oldest commits
   fba736ff1 / a732b00c5 (2025-03-14); `git tag --contains a732b00c5` earliest 5.1.0.alpha, 5.1.0;
   `git show 5.1.0:src/pymodaq/control_modules/thread_commands.py` has UPDATE_STATUS (line 13), and 5.2.0 at
   packages/pymodaq/src/pymodaq/control_modules/thread_commands.py:23. rules.py:351 (PMQ107) suggests pymodaq>=5.2.0,
   so the import path and enum exist in every targeted version. No veto.
4. Tests: packages/pymodaq_utils/tests/plugin_scaffold_test.py:42-47 new parametrized test over all 5 KINDS, asserting
   exact strings (no 'Update_Status', the import line, the exact emit call). Run on dev_agent code as
   plugin_scaffold_review_tmp_test.py: 5 failed (new test, all kinds), 3 passed (existing); file deleted, git status clean.
   Passing on branch code: verified by template text matching the asserted strings; full run on branch unverified
   (specialist reports 8 passed).
5. Docs/docstrings: none changed. Comments unchanged.

## Findings
none

summary: Plugin scaffold templates now import ThreadStatus and emit ThreadCommand(ThreadStatus.UPDATE_STATUS, '<msg>') instead of the legacy 'Update_Status' list form (enum present since pymodaq 5.1.0), with a test over all five kinds.
