verdict: approve
public_api: no
behaviour_change: yes
fails_without_fix: yes

## Choices and why

- **Where the fix goes.** The fix changes the bodies of `ArgMeanProcessor.operate` and `ArgStdProcessor.operate` only. `DataProcessorBase.flatten_signal_dim` is not touched. Changing the shared helper was the alternative, but it would also affect argmin/argmax and every other processor. The task names only these two functions.
- **Broadcast `values` to `dat.shape` and reduce on `axis=-1`.** Each flattened array has the shape `(nav..., N)` with the signal axis last, so `axis=-1` always picks the signal axis. Before, `np.average` got the 1D signal-axis values together with N-D weights and `axis=len(new_shape)-1`. numpy raises `AxisError` for that as soon as there is a navigation axis. The other option was passing `values` in place of `weights` and averaging by hand. The task conditions require broadcasting, and `np.broadcast_to` copies nothing.
- **`w_avg[..., np.newaxis]` and not `keepdims=True`.** The task conditions say "no numpy pin", and this form works on every numpy version without checking for `keepdims` support. `np.atleast_1d` on `w_avg` was replaced by `np.asarray`. Without a navigation axis `w_avg` is 0-d, `[..., np.newaxis]` makes it shape (1,), and the result is still shape (1,), as before.
- **`distribution=sub_data.distribution` only on argmean.** The task asks for it on argmean, to match argmin/argmax. argstd still does not pass it. This was left out on purpose because the task block does not ask for it, so for spread data argstd still returns the default distribution (see the outside line below).
- **Left out.** The argmean and argstd bodies are still duplicated (the task says so explicitly). `new_shape` is still unpacked but no longer used. The docstrings still talk about "indexes of the minimum".
- **Test.** A new parametrized test builds Gaussians with one navigation axis (`nav_indexes=(0,)`) and checks: output shape `(Nnav,)`, `nav_indexes == (0,)`, and each row equal to `np.average` (argmean) or to the weighted standard deviation (argstd), with rtol and atol 1e-9. The no-navigation test is unchanged except for its first comment. That comment said argmean/argstd raise with a navigation axis, which is no longer true, and the task allows rewording it.
- **What a reader could wrongly expect.** On spread data, argmean's result now carries `distribution=spread`; before, it carried the default (uniform). Without a navigation axis the numeric results are unchanged.

## Findings

None blocking. Checked:
- `merge_gate.py lint`: LINT OK, 36 changed lines, product files only, trailers present.
- The diff matches the task conditions point by point. No drive-by edits and no reformatting. Only the comment at `packages/pymodaq_data/tests/processeor_test.py:77` changed, which the task allows.
- Fails without the fix: the branch's test file run against dev_agent code gives `test_argmean_argstd_with_navigation_axis[argmean]` and `[argstd]` FAILED (`AxisError: axis 1 is out of bounds for array of dimension 1`), 10 others pass. The temporary file was removed and `git status` is clean.
- With the fix: 12 passed (branch source extracted to a temp dir and loaded first via PYTHONPATH).
- Coverage of process_to_scalar.py: dev_agent 120 statements, 8 missed (93%); branch 122 statements, 8 missed (93%). Not lower.
- Extra manual check: two navigation axes, `nav_indexes=(0,1)`, data (3,4,101). Result shape (3,4) and values match `np.average` and the weighted standard deviation for both processors.
- Callers: no other code in `packages/` references `ArgMeanProcessor` or `ArgStdProcessor` by name. They are only reached through the factory keys 'argmean' and 'argstd'.

outside: packages/pymodaq_data/src/pymodaq_data/post_treatment/process_to_scalar.py:ArgStdProcessor.operate | argstd does not forward distribution= to DataCalculated, unlike argmean/argmin/argmax
outside: packages/pymodaq_data/src/pymodaq_data/post_treatment/process_to_scalar.py:ArgMeanProcessor|stale docstring | argmean/argstd docstrings describe argmin "indexes of the minimum", copy-paste

summary: argmean and argstd no longer raise AxisError on data with navigation axes, and argmean now passes on the input's distribution, with a new parametrized test that fails on dev_agent.
