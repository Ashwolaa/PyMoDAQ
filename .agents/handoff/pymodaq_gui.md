# Handoff: pymodaq_gui — 2026-12-06 /optimize-merge (max 40 lines, overwrite each run)

## Done
- Merged earlier: PR #52 (pymodaq_utils reconcile-on-load-2), synced this run.
- T-pymodaq_gui-007 ran 2026-12-06 (branch agent/pymodaq_gui/hygiene/2026-12-06): rebased, static checks ok.

## Blocked
- T-pymodaq_gui-007: pr-reviewer verdict `changes` (report .agents/reports/pymodaq_gui/2026-12-06-pr-review-T-pymodaq_gui-007-r1.md).
  The code is correct but misses two lines the task asked for: remove `import time` at managers/settings/subentries.py:2
  and `from collections import OrderedDict` at parameter/pymodaq_ptypes/tableview.py:2. Nothing else to change.
  Needs `/optimize-run T-pymodaq_gui-007` (rework by a specialist), then `/optimize-merge`.
- T-pymodaq_gui-008 (accept the reworded task in the plan).

## Awaiting the human
- GRILL monaco-run-concurrency (`/optimize-grill monaco-run-concurrency`).
- T-006, T-009 proposed: need the owner's go.

## Open findings
- Filed this run: roi.py remaining F401 (TYPE_CHECKING, List, plot_utils); filter.py unused List, Tuple.

## Queue
- Avoid files with processEvents() (owner branch cleanup/reduce-process-events).

## Next step
- `/optimize-run T-pymodaq_gui-007` to apply the two missing removals, then `/optimize-merge T-pymodaq_gui-007`.
