verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq-001 r1 — agent/pymodaq/hygiene/2026-12-05 @ b59c84998 vs origin/dev_agent @ f7476630e
Run id: 2026-12-05-merge-T-pymodaq-001-r1. No previous report.

## Checks
1. Task match / drift: one commit, one file, +1/-40. Removes exactly the first `ini_stage_init` (dev_agent move_utility_classes.py:532-569, plus its trailing blank line) and drops `# type: ignore[no-redef]` on the shim (allowed by the task notes). No other line touched. `merge_gate.py lint --branch agent/pymodaq/hygiene/2026-12-05 --task-id T-pymodaq-001`: LINT OK, 41 changed lines, product files only, trailers present.
2. Correctness: verified at runtime on dev_agent: `DAQ_Move_base.ini_stage_init.__code__.co_firstlineno == 962` (the shim), so the removed body was never bound; runtime unchanged. Branch file parses (ast). The shim delegates to `ini_controller_init(self, old_controller=None, new_controller=None, slave_controller=None)`, which exists. Imports still used on the branch: `edict` (move_utility_classes.py:910 `@Slot(edict)`), `HardwareController` (:45, :932), `Optional` (many). Other `ini_stage_init` references in packages/ (pymodaq_utils plugin_tools/rules.py:649-651, plugin_rules_test.py:277) are name-based, unaffected.
3. Behaviour / API: shim name, signature, defaults, docstring and DeprecationWarning text unchanged (branch :923-928); docs/src/developer_folder/legacy_to_current.rst:70 still matches. docs/legacy_to_current.py has no line-number dependence. Hard rule 1 respected.
4. Tests: hygiene removal of dead code, no bug fix, no test change required (fails_without_fix n/a).
   PyQt6 1 failure (legacy_to_current_test.py::test_page_is_up_to_date) reported pre-existing on base by the caller (not re-run by me: unverified). PySide6 abort (rc 134, no test id): removing a never-bound method body cannot change object lifetimes or threading; consistent with open finding `pyside6-suite-abort-no-dump`. Implausible cause; PR CI covers both backends.
5. Docs: commit message claims (shadowed at class build, shim kept verbatim, type-ignore dropped) all match the code.

## Findings
none

git status after review: clean except pre-existing `.agents/findings.jsonl` modification (not mine).

summary: Removes the dead first `DAQ_Move_base.ini_stage_init` body that was shadowed by the deprecation shim at class build; runtime and public API unchanged.
