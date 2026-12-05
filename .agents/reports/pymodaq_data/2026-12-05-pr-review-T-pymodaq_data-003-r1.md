verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq_data-003 r1 (run 2026-12-05-merge-T-pymodaq_data-003-r1)
Branch agent/pymodaq_data/hygiene/2026-12-05, one commit 8134fe42c, 2 files, +8/-10.

## Checks
1. Task match / drift: diff touches only data.py and h5modules/backends.py; hyperspy.py untouched (not in diffstat).
   `merge_gate.py lint`: LINT OK (18 changed lines, product files only, trailers present). No reformatting:
   each changed line only appends `, stacklevel=2` or is a deleted line.
2. data.py:1755 (dev_agent) bare `self.shape` removed: `AxesManagerBase.shape` (data.py:1714) only returns
   `self._data_shape`; no subclass in data.py or elsewhere in packages/ overrides it; `_data_shape` is set first
   in `__init__` (data.py:1611), so the expression could not raise either. No side effect lost.
3. backends.py:348 `pass` after an if/else where both branches `return` in `GROUP.children_name`: unreachable, removal correct.
4. stacklevel=2 added at exactly the 8 listed calls (dev_agent lines 1502, 1505, 1566, 1881, 1913, 1918, 2070, 2075);
   no other warnings.warn touched. Only effect is the reported warning location; category/message unchanged, so
   filters (e.g. data_test.py:2217 simplefilter('error')) behave the same.
5. No test in packages/pymodaq_data/tests checks warning filename/lineno/stacklevel (grep), condition met.
6. Tests: hygiene task, no bug fix, no new test needed (fails_without_fix n/a). Full test run on the branch not
   repeated by this review (unverified here; caller reports local checks green, CI on the PR).
7. Docs: commit message claims match the code (nav_indexes setter, GROUP.children_name, eight calls).
   Note for the PR text (plan condition): it must not claim stacklevel=2 points at user code for 1502, 1505, 1566,
   1881 (they sit in private helpers, so level 2 points at the internal caller); the commit message does not claim this.

## Findings
none

summary: Removes a side-effect-free bare `self.shape` expression and an unreachable `pass`, and adds stacklevel=2 to eight data-module warnings, with no behaviour or API change.
