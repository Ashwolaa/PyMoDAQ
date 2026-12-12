verdict: changes
public_api: no
behaviour_change: yes
fails_without_fix: yes

## Choices and why
- Placement: the fix is one keyword argument, `distribution=sub_data.distribution`, added to the `DataCalculated(...)` return of `ArgStdProcessor.operate`. This is the same thing `ArgMaxProcessor`, `ArgMinProcessor` and `ArgMeanProcessor` already do in this file (checked on the branch). The alternative was to change `DataCalculated` or `DataProcessorBase` so that every processor inherits the distribution. That was not chosen because the task conditions allow only the argstd return line and docstring wording.
- Behaviour: spread (non-uniform) input to `argstd` now gives a spread result. Before, the result was always uniform, the default in `data.py`. Uniform input still gives a uniform result, so it is unchanged. No in-repo caller other than the tests uses `argstd` by name (checked with grep across `packages/`). Whether external plugins rely on the old uniform result is unverified.
- Docstrings: the argmax Notes now say "maximum" instead of "minimum". In the argmean and argstd docstrings, the argmin/argmax flatten/unravel text, which those functions do not do, is replaced by a short description of the weighted mean and the weighted standard deviation. This matches the code (`np.average(..., weights=dat)` and the weighted sqrt-variance formula). The argmin docstring was not touched: it was already correct.
- Test: a new, separate function `test_argstd_keeps_distribution` is added and lines 76-105 are untouched. Its input is built with `DataDistribution['spread']`, because a default (uniform) input would pass on the old code too. It asserts that the output distribution equals the input distribution. It does not check the numbers again: `test_argmean_argstd_with_navigation_axis` already checks them on uniform input.
- Left out: the other processors were not touched, the distribution is not added to the error arrays, and argstd gets no NaN or zero-weight handling.

## Findings
- packages/pymodaq_data/src/pymodaq_data/post_treatment/process_to_scalar.py:239 | `w_avg = np.asarray(` was changed to `w_avg =np.asarray(`. This edits a line the task did not ask to touch (condition "no reformatting", hard rule 5) and adds a pycodestyle E225 issue. Fix: restore `w_avg = np.asarray(np.average(values_b, axis=-1, weights=weights))` exactly as on dev_agent.

## Verification
- `merge_gate.py lint`: LINT OK (39 changed lines, product files only, trailers present).
- I ran the branch's `processeor_test.py`, copied as `processeor_review_tmp_test.py`, against the dev_agent code. `test_argstd_keeps_distribution` FAILED (uniform != spread) and the 12 other tests passed. I then deleted the file, and `git status` was clean.
- I did not run the suite on the branch code myself (unverified here). The specialist reports that its local checks passed.
- The task is in the hygiene specialty but changes behaviour. The task block explicitly asks for this change, so it is not drift.

summary: ArgStdProcessor now keeps the input data distribution (spread in, spread out, like argmax/argmin/argmean) and the argmax/argmean/argstd docstrings are corrected, but one stray whitespace edit on the `w_avg` line must be reverted.
