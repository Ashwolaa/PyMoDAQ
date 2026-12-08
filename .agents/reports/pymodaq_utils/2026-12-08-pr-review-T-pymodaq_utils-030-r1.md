verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq_utils-030 r1 (run 2026-12-08-merge-T-pymodaq_utils-030-r1)
Branch: agent/pymodaq_utils/test-quality/2026-12-08-make-the-two, one commit 493e6b9af, 1 file, +9/-1 (tests only).

## Choices and why
- **What is stubbed, and where.** Only `PythonEnvironment.from_freeze` is replaced, inside `test_cli_fix_classifiers`
  (monkeypatch, so it is undone after the test). The specialist profiled the test first (pyinstrument, its report
  `.agents/reports/pymodaq_utils/2026-12-08-T-030-specialist.md`): all the time is the first `import pymodaq` made
  by the fake plugin; 11.2 s of it is the environment backup's real `pip freeze`, 9.8 s is plugin discovery.
  The binding conditions allow stubbing only the cost the profile names, and only if the fix path stays real.
  The pip subprocess is unrelated to classifiers and is covered for real by `environment_test.py::test_freeze`.
  Plugin discovery was left real: it is the pymodaq import the CLI needs to load the plugin.
- **Stub level.** The stub returns `PythonEnvironment._from_stream(io.BytesIO(b'somepackage==1.0\n'))`, so
  `EnvironmentBackupManager` and the freeze-parsing code still run. An alternative, replacing the whole backup manager,
  was tried by the specialist and rejected because `environment.py` coverage fell from 77% to 57% (their report).
  The fake environment is saved as a backup, but into the per-session temp config folder that `tests/conftest.py`
  sets via `PYMODAQ_CONFIG_DIR`, never into the real `~/.pymodaq` (checked in conftest).
- **test_freeze left unchanged.** The binding conditions forbid stubbing its subprocess and allow `@pytest.mark.slow`
  only if the marker is registered and CI runs it. No `slow` marker is registered in `packages/pymodaq_utils/pyproject.toml`
  or the workflows (checked), so nothing was changed. Making `pip freeze` itself faster is a product change and would
  be its own task (filed below as an outside line).
- **What a reader could wrongly expect.** The stub has no effect if `pymodaq` was already imported earlier in the same
  pytest process, as the code comment says. In the current folder order nothing imports pymodaq earlier: the earlier
  `plugin_extension_*` tests only hold pymodaq imports inside code strings. Checked by a full-folder run where this
  test was the slow one. So the gain is real in CI order, but it relies on the order of test files. The title says
  "the two" tests, but only one got faster. The assertions (`classifiers updated`, `Works on: Windows`) and their
  order are unchanged.

## Verification
- `merge_gate.py lint`: LINT OK (10 changed lines, product files only, trailers present).
- Task match: diff stays inside the test file, with no edits to untouched lines; no product file changed.
- `monkeypatch.setattr(PythonEnvironment, 'from_freeze', staticmethod(...))`: `from_freeze` is a staticmethod
  (environment.py:215) called as `PythonEnvironment.from_freeze()` (environment.py:52), so the patch is hit.
  pytest restores the original class `__dict__` entry afterwards.
- Timing (PyQt6, offscreen, WSL, noisy): dev_agent file alone 22.4 s for the test; branch copy alone 15.5 s; branch
  copy in a full-folder run 16.2 s (folder 42.8 s with the extra copy, 405 passed 1 skipped). The temp copy was deleted and `git status` is clean.
- Code comment claims checked: the ~7-11 s matches the profile (11.2 s) and my measurement (~7 s gained);
  test_freeze does call `from_freeze` twice (environment_test.py:70-72); the backup manager and parsing are not stubbed.
- Coverage before == after (environment 77%, checks 72%, platforms 93%): taken from the specialist report, unverified by me.
- PySide6 run: specialist reports folder 39.1/37.7 s green; unverified by me (only PyQt6 run here).

## Findings
none

outside: packages/pymodaq_utils/src/pymodaq_utils/environment.py:PythonEnvironment.from_freeze | real pip freeze costs 7-11 s wall time per call (test_freeze and every first pymodaq import); a faster product-side listing would be its own task (unverified that importlib.metadata output matches pip freeze)

summary: Stubs only the real `pip freeze` that pymodaq's first import runs inside test_cli_fix_classifiers (about 7 s saved, same assertions and coverage); test_freeze is left untouched as the binding conditions require.
