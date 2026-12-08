# Plan: pymodaq_data — 2026-12-08
base commit: 987e4a1c9   mode: run

Second pilot of the report-only test audit (the first: T-pymodaq_utils-028, report `.agents/reports/pymodaq_utils/2026-12-07-test-audit-tests.md`). Lessons from that pilot, bound here: the pilot's report claimed an import was covered at the top of a file without checking each name; the decider caught it. Check every claim of "covered elsewhere" against the file.

## T-pymodaq_data-006 Test audit of packages/pymodaq_data/tests (report only)
- scope: pymodaq_data   specialty: test-audit
- risk: low (reads only)
- files: `packages/pymodaq_data/tests/` (10 entries incl. the `h5module_test` folder); one test-agent per group if too large for one run, the report names the files it covered
- conditions: report only, format in `.claude/agents/test-agent.md` (Findings / Commands run / Not checked); no test or product file changed, nothing deleted or skipped; pyqt6 and pyside6 both (the first audit ran pyqt6 only); rerun a suspect test 3 times; coverage from `pytest --cov` for the package; every "duplicate" or "covered elsewhere" claim is verified against the file, name by name; a finding is a fact with evidence; any later deletion or weakening is its own task and goes to decider-test-change
- verdicts: owner-approved 2026-12-08 (read-only pilot; decider-test-change decides any later deletion)
- status: done — audit report .agents/reports/pymodaq_data/2026-12-08-test-audit-h5module_test.md, 7 finding(s); no test changed, deletions need a task
