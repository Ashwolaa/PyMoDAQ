verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq-004 r1 (branch agent/pymodaq/hygiene/2026-12-05-replace-three-bare, head d198a0a54)

Findings: none blocking.

- packages/pymodaq/src/pymodaq/extensions/data_mixer/data_mixer.py:188 - bare `except :` -> `except Exception as e:` + `logger.debug(...)`; module logger defined at :30; `self.connect_detectors()` still runs after the try.
- packages/pymodaq/src/pymodaq/extensions/daq_logger/daq_logger_legacy.py:448 - same change for actuators; module logger at :34 (module-level `logger`, not `self.logger`, which is an H5Logger/DataBaseLogger); `self.connect_actuators()` still runs.
- packages/pymodaq/src/pymodaq/extensions/daq_logger/daq_logger_legacy.py:465 - same for detectors; `self.connect_detectors()` still runs.
- Not narrowed (Exception, not TypeError), no re-raise, as the task notes require. Only difference from before: KeyboardInterrupt/SystemExit are no longer swallowed, which is the intended hygiene outcome, not a functional change.
- Drift: none. Diff is exactly the 3 sites, 12 changed lines, no reformatting of untouched lines. `merge_gate.py lint`: LINT OK (product files only, trailers present).
- Public API: no names, signatures, defaults or return values changed; only private-flow exception handling.
- Tests: hygiene task, no bug fix, no test required (n/a). Caller reports pymodaq suite green under PyQt6 and PySide6 (942 passed); not rerun here.
- Docs: none touched; commit message claims (PySide6 RuntimeError, connect call still runs) are consistent with the code; the PySide6 RuntimeError claim itself unverified here.

summary: Replaces three silent bare excepts around signal disconnects in DataMixer and DAQ_Logging with `except Exception` plus a debug log, keeping the reconnect path unchanged.
