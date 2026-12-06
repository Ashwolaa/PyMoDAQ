verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq-015 r2 (branch agent/pymodaq/docs/2026-12-06, run 2026-12-06-merge-T-pymodaq-015-r2)

## Previous report (r1)
r1 approved with no findings. The branch is unchanged since r1: one commit d4722b05f, same one-line diff.
The r2 review comes from the merge retry after flaky PR CI (plan status: blocked — flaky pyside6
extension_loading_test), not from review findings.

## Checks
1. Task match and drift: the only change is packages/pymodaq/pyproject.toml:116, `changelog.html` -> `changelogs.html`,
   which is what the task block asks. No other line is touched. `merge_gate.py lint`: `LINT OK: agent/pymodaq/docs/2026-12-06,
   2 changed lines, product files only, trailers present` (Agent-Run: 2026-12-06-run-T-pymodaq-015).
2. Correctness: docs/src/changelogs.rst exists and there is no changelog.rst. docs/src/conf.py has no redirect.
   The new URL matches the one the GUI already uses: packages/pymodaq_gui/src/pymodaq_gui/utils/shared_ui.py:35
   `CHANGELOG_URL = ".../en/latest/changelogs.html"`. No other packages/*/pyproject.toml has a Changelog URL.
   Live HTTP resolution of the URL: unverified (not checked over the network).
3. Behaviour and API: only the package metadata URL changes. No code, name, signature or default changes.
4. Tests: n/a. This is a metadata-only docs fix and nothing in the suite can test it.
5. Docs: the URL matches the page that docs/src/changelogs.rst builds.

## Findings
none

summary: Fix the PyPI Changelog link of pymodaq to point at the real docs page `changelogs.html` (one-line metadata change, same URL the GUI already uses).
