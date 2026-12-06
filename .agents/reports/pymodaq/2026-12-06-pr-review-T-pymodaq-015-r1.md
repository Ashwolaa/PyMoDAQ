verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq-015 r1 (branch agent/pymodaq/docs/2026-12-06, run 2026-12-06-merge-T-pymodaq-015-r1)

## Checks
1. Task match and drift: diff is one line, packages/pymodaq/pyproject.toml:116, `changelog.html` -> `changelogs.html`,
   exactly what the task block asks. No other file or line touched. `merge_gate.py lint`: `LINT OK: 2 changed lines,
   product files only, trailers present` (Agent-Run: 2026-12-06-run-T-pymodaq-015 present).
2. Correctness: docs/src/changelogs.rst is the only changelog page (docs/src/changelogs/ holds the release_*.rst
   includes); no `changelog.rst` and no redirect config in docs/src/conf.py (grep "redirect": none). The app already uses
   the same target: packages/pymodaq_gui/src/pymodaq_gui/utils/shared_ui.py:35 `CHANGELOG_URL = ".../en/latest/changelogs.html"`.
   No other pyproject in packages/ carries a Changelog URL. Live HTTP resolution of either URL: unverified (no network check).
3. Behaviour and API: package metadata URL only (PyPI project links); no code, name, signature or default changes.
4. Tests: n/a, metadata-only docs fix; nothing testable in the suite.
5. Docs: the new URL matches the page name built from docs/src/changelogs.rst.

## Findings
none

summary: Fix the PyPI Changelog link of pymodaq to point at the real docs page `changelogs.html` (one-line metadata change, same URL the GUI already uses).
