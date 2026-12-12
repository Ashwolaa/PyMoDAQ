verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

## Choices and why
- Placement: the fix is one keyword argument, `distribution=sub_data.distribution`, added to the `DataCalculated(...)` return in `ArgStdProcessor.operate`. `ArgMaxProcessor`, `ArgMinProcessor` and `ArgMeanProcessor` in the same file already do this. Another option was to change `DataCalculated` or `DataProcessorBase` so that every processor inherits the distribution. That was not chosen because the task conditions allow changes only to the argstd return line and to docstring wording.
- Behaviour: when the input to `argstd` is spread (non-uniform), the result is now spread too. Before this change, the result was always uniform, which is the default in `data.py`. Uniform input still gives a uniform result. In `packages/`, only the tests call `argstd` by name (grep in r1). Whether external plugins rely on the old uniform result is unverified.
- Docstrings: the argmax Notes now say "maximum" instead of "minimum". The argmean and argstd docstrings described flatten/unravel steps that these functions do not perform. That text is replaced with a short description of the weighted mean and the weighted standard deviation, which matches the code (`np.average(..., weights=...)` and the weighted sqrt-variance). The argmin docstring was already correct and was left alone.
- Test: a new, separate function `test_argstd_keeps_distribution` is added, and the existing lines 76-105 are untouched. Its input is built with `DataDistribution['spread']`, because a default (uniform) input would also pass on the old code. It asserts that the output has the same distribution as the input. It does not recheck the numbers, because `test_argmean_argstd_with_navigation_axis` already covers the values on uniform input.
- Left out: the other processors are not touched, the error arrays get no distribution, and argstd gets no handling for NaN or zero weights.
- What a reader could wrongly expect: this is filed as a `hygiene` task but it changes behaviour (spread in now gives spread out). The task block asks for this change explicitly, so it is not drift. The PR body should say so (task condition).

## Previous review (r1)
- process_to_scalar.py:239, stray `w_avg =np.asarray(` whitespace edit: FIXED by commit ec548338c. The `w_avg` assignment no longer appears in `git diff dev_agent...branch`.

## Findings
None.

## Verification
- `merge_gate.py lint --branch agent/pymodaq_data/hygiene/2026-12-12 --task-id T-pymodaq_data-023`: LINT OK (37 changed lines, product files only, trailers present).
- I ran the branch's test file, copied as `processeor_review_tmp_test.py`, against the dev_agent code: `test_argstd_keeps_distribution` FAILED (uniform != spread) and the other 12 passed. I deleted the file afterwards and `git status` was clean.
- I ran the branch's `processeor_test.py` against the branch code, using a temporary `git archive` export with PYTHONPATH pointing at it (I confirmed the module loaded from that export): 13 passed. I did not run the full pymodaq_data suite on the branch myself (unverified here).
- The diff touches only the argstd return, the three docstrings, one import and the new test. It stays in scope.

summary: ArgStdProcessor now keeps the input data distribution (spread in gives spread out, like argmax/argmin/argmean), and the argmax/argmean/argstd docstrings are corrected; the stray whitespace edit flagged in r1 is reverted.
