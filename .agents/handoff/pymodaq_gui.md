# Handoff: pymodaq_gui — 2026-12-05 /optimize-plan (max 40 lines, overwrite each run)

## Done
- Plan .agents/plans/2026-12-05-pymodaq_gui.md (run 2026-12-05-plan-pymodaq_gui): 4 tasks, 1 approved, 2 proposed, 1 blocked.
- Plan 2026-11-26: T-001..T-005 all merged (PRs #29-#33, human merged #29-#32 on 2026-11-27); statuses corrected.
- Scan .agents/scans/pymodaq_gui-cc03e917430f.md, sha256 d0015a0c...ecf3e; jscpd duplication now 1.71%.

## Awaiting the human
- GRILL monaco-run-concurrency: editor/monaco.py:215-217 freezes the GUI on re-run (`/optimize-grill monaco-run-concurrency`).
- T-008 blocked: both decisioners veto the skip; accept the reworded task in the plan (diagnose, product fix or runtime xfail, coverage diff).
- T-006 (tests) and T-009 (UI + public API DEFAULT_STATES) proposed: need the owner's go.

## Open findings (ranked)
- none open: roi.py remaining-unused-imports + flake8-syntaxwarning-escape-457 -> T-007 (planned); test-icon-qt-preexisting-fail -> T-008 (planned, task blocked).
- editor_test / editor_cache_test collection errors (QtWebEngine) are pre-existing.

## Blocked
- T-pymodaq_gui-008 (see above).

## Queue
- Approved: T-pymodaq_gui-007 (unused imports + roi.py docstring escape, hygiene, low).
- Avoid files with processEvents(): owner's branch cleanup/reduce-process-events.

## Next step
- Agents: `/optimize-run pymodaq_gui` for T-007.
- Human: answer the grill; approve or reword T-006, T-008, T-009.

## Evidence
- .agents/reports/pymodaq_gui/2026-12-05-plan-advisors.md (advisors, open findings verbatim, triage)
