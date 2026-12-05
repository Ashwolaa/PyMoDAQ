# Grill: monaco-run-concurrency

## Decision
In the Monaco editor app, pressing Run while a previous script is still running freezes the UI:
`packages/pymodaq_gui/src/pymodaq_gui/editor/monaco.py:215-217` calls `self._thread.quit()` then `self._thread.wait()`
on the GUI thread, but the old `Runner` is blocked in `proc.communicate()` (`monaco.py:139`), so `quit()` has no effect
and `wait()` blocks until the user's script exits. The `Runner` also writes to a `QTextEdit` (`Redirect(display)`) from
its worker thread, which Qt does not allow. Fixing it means choosing what a second Run does, and the choices give
different user-visible behaviour and different code (small patch vs. QProcess rewrite with a Stop action).
Found by advisor-performance (code read, not run), kept as a GRILL by decider-triage, plan 2026-12-05-pymodaq_gui.

## Questions
1. What should Run do while a previous script is still running?
   Recommended: kill the previous run (terminate, then kill after a short timeout), say so in the output pane, then start the new one. It matches what an editor user expects and never blocks the GUI.
2. Keep `subprocess.Popen` + `QThread` + `Runner`, or switch to `QProcess` (asynchronous, no worker thread, output streamed via `readyReadStandardOutput`)?
   Recommended: `QProcess`. It removes the thread and the cross-thread `QTextEdit` writes, and it streams output as it arrives instead of only at exit.
3. Add a Stop action to the toolbar (icon + tooltip), enabled only while a script runs?
   Recommended: yes, it is the natural pair of Run once a run can be killed; it is a UI change, so it ships with before/after screenshots.
4. Stream stdout/stderr live, or keep the current "print everything at the end" behaviour?
   Recommended: stream live (comes for free with `QProcess`).
5. Scope of the PR: fix on the fork via an agent task (`proposed`, UI scope, waits for you), or leave it to you as an upstream change?
   Recommended: agent task on the fork, `proposed`, so you review it before anything goes upstream.

## Answers

## Direction
