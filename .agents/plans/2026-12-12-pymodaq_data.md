# Plan: pymodaq_data — 2026-12-12 (focus: findings filed since the 2026-12-10 plan)
base commit: 36c17c5c5   mode: run   scan: .agents/scans/pymodaq_data-13a17cae73ea.md (sha256 455a15ce7b6d32c4286fee1d68552e5ae1fa01084fcd8285a2299e0545b79c53)
scanners missing: none reported in the scan file (not checked beyond a grep for "missing")

Open findings at planning time (findings.py list --scope pymodaq_data --status open, verbatim): see
`.agents/reports/pymodaq_data/2026-12-12-plan-open-findings.txt` (8 findings: tmp config dir, three duplicates of data.py:1674, as-is dynamic dtype, argstd distribution, argmean/argstd docstrings, PlotColors outer generator).

Triage answers: the three data.py:1674 findings are duplicates (the method is `AxesManagerBase._has_get_axis_from_index`, the titles name `get_axis_from_index`) -> T-025. argstd distribution + docstrings -> T-023. as-is dynamic -> T-024. Bool NaN fill (not in findings.jsonl, source: T-020 review r1 line 14): not a bug, folded into T-024 as a pinning test, PR body states True -> False. Dropped: tmp config dir (belongs to pymodaq_utils, grep of config.py finds no rmtree, unconfirmed), PlotColors outer generator (in-repo callers pass lists/None, very low value). Performance advisor's claim that argmean also lacks `distribution` is wrong (argmean passes it, process_to_scalar.py:219). No GRILL. No arbiter needed: A, B, C touch process_to_scalar.py, saving.py, data.py; T-017 (file_copy.py) is unchanged and stays proposed.

## T-pymodaq_data-023 argstd keeps distribution; fix processor docstrings
- scope: pymodaq_data   specialty: hygiene   risk: low
- files: `packages/pymodaq_data/src/pymodaq_data/post_treatment/process_to_scalar.py:249-250` (return), docstrings `:144` (argmax Notes says minimum), `:199-208` (argmean), `:227-237` (argstd summary "signal mean axis values"), `packages/pymodaq_data/tests/processeor_test.py` (new test after line 105)
- finding: packages/pymodaq_data/src/pymodaq_data/post_treatment/process_to_scalar.py:ArgStdProcessor.operate
- also closes: packages/pymodaq_data/src/pymodaq_data/post_treatment/process_to_scalar.py:ArgMeanProcessor|stale docstring
- conditions: only the argstd return (add `distribution=sub_data.distribution` like lines 159/190/219) and docstring wording change, no reformatting; argmax Notes say maximum, argmean/argstd describe the weighted mean / weighted std and drop the flatten/unravel text; new separate test function, lines 76-105 untouched, input built with `distribution=DataDistribution.spread` and assert the result is spread (default is uniform, data.py:234-237, so a default input proves nothing); show it fails on the old code; PR body notes spread input to argstd now gives spread output
- verdicts: decider-compat-risk: approve — real bug, no name or signature change, outside plugin dependence on the old uniform result unverified; decider-test-change: approve — test added only, conditions above
- status: blocked — review: ArgStdProcessor now keeps the input data distribution (spread in, spread out, like argmax/argmin/argmean) and the argmax/argmean/argstd docstrings are corrected

## T-pymodaq_data-024 add_array: clear error for unresolved 'as_is'; pin bool NaN fill
- scope: pymodaq_data   specialty: test-quality   risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/h5modules/saving.py:350-354` (default array_type), `:364`, `:373` (np.dtype calls), `:374-376` (bool branch, test only), `packages/pymodaq_data/tests/h5module_test/saving_test.py` (new tests next to line 141)
- finding: packages/pymodaq_data/src/pymodaq_data/h5modules/saving.py:H5SaverLowLevel.add_array|as-is-dynamic-dtype
- conditions: raise a TypeError (plain or small private subclass; a bare ValueError is a veto, a new public exception name falls under hard rule 1) with a message naming 'as_is', checked only where the dtype is resolved (enlargeable branch ~364, scan-dim branch ~373), never eagerly at line 350; fires only when array_to_save and array_type are both None and the value is still 'as_is'; no fallback dtype, no signature or config default change; new tests only, both backends (tables, h5py): (a) `pytest.raises(TypeError, match='as_is')`, shown failing on old code, (b) explicit array_type still works, (c) bool array with NaN fill reads back all False under `warnings.simplefilter('error')`, shown to fail if the `isfinite` guard is removed; before/after coverage for saving.py, not lower; no Qt binding matrix (no Qt in the test file, unverified); PR body states the bool NaN fill is now False (was True before T-020, PR #82)
- verdicts: decider-compat-risk: approve — conditional on TypeError compatibility and resolve-site check; decider-test-change: round 1 veto (no diff to review, plan stage), round 2 approve with conditions above (verbatim: "Approve the plan, with conditions.")
- status: approved — owner, 2026-12-12

## T-pymodaq_data-025 Axes manager: index == ndim is out of range
- scope: pymodaq_data   specialty: refactor   risk: medium
- files: `packages/pymodaq_data/src/pymodaq_data/data.py:1674` (`>` to `>=` in `AxesManagerBase._has_get_axis_from_index`), `packages/pymodaq_data/tests/data_test.py` (new tests near 719-733)
- finding: packages/pymodaq_data/src/pymodaq_data/data.py:AxesManagerBase._has_get_axis_from_index|gt-should-be-ge
- also closes (duplicates): packages/pymodaq_data/src/pymodaq_data/data.py:get_axis_from_index|gt-vs-gte, packages/pymodaq_data/src/pymodaq_data/data.py:get_axis_from_index|gt-should-be-gte
- conditions: change only the one comparison; behaviour change for DataUniform.get_axis_from_index(ndim, create=False): warning + [None] becomes IndexError (create=True already raised), stated in the PR body; DataSpread (2064-2069) still returns [None]; new tests only: uniform raises IndexError for index ndim with create True and False and for `_has_get_axis_from_index(ndim)`, spread returns [None] for both create values (put under the nav/sig check at 2071), ndim-1 still works; no existing test asserts the old behaviour (searched, unrun); run pymodaq_data suite, layering_test, and pymodaq_gui viewer tests under PyQt6 and PySide6; external plugin use of get_axis_from_index unverified (.agents/plugins/api-usage.md missing)
- verdicts: decider-compat-risk: approve — callers read in pymodaq, pymodaq_gui, pymodaq_data stay in range, no warn-first needed; decider-test-change: approve — tests added only, conditions above
- status: approved — owner, 2026-12-12

## T-pymodaq_data-017 (unchanged)
FileCopier.copy per-destination lock, see plan 2026-12-08-pymodaq_data-r2.md. Stays proposed, unchanged.
