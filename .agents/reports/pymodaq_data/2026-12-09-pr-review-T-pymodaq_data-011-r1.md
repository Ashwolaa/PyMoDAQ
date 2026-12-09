verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a
## Choices and why

- **Where**: only `packages/pymodaq_data/tests/processeor_test.py` changes (1 file, +71/-26, 97 lines, under the 300 cap). The file name is kept, misspelling included, as the task asked ("keep a collectable file name"). Renaming it to `processor_test.py` would have been possible but was not asked for and would make the history harder to follow.
- **Module-level script turned into fixtures**: the 2D Gaussian stack (10 nav x 100 x 200) and the factory are now built in the `signals` and `processors` fixtures, with the same parameters as the old script (`Nsigx`, `Nsigy`, `Nnav`, `gauss2D` arguments unchanged). Before, the work ran at import time and pytest collected 0 tests (checked on dev_agent: "no tests collected"). Now it runs per test and the branch collects 10 tests.
- **What was dropped**: the `print` calls (the task allows this) and the empty `config_processors = {}` dict. Passing `**{}` to `get('sum')` does nothing, so no check is lost. The builders/functions prints became asserts: `'sum'` is in `builders['DataProcessorFactory']` and in `functions`. `len(builders) > 0` is a weak check on its own, because `_builders` is shared by every `ObjectFactory` subclass (pymodaq_utils/factory.py:47), but the `'sum'` membership checks next to it are exact.
- **The sum check the task asked for**: it uses the same crop as the old script, `isig[25:75, 75:125]`, and compares against `np.sum(dat[:, 25:75, 75:125], axis=(1, 2))` with `assert_allclose`. It also checks the shape `(10,)`, `len == 1` and `nav_indexes == (0,)`.
- **Beyond the minimum asked**: the specialist added parametrized checks of mean/std/max/min/sum against numpy, of argmax/argmin against numpy's argmax + unravel_index mapped to axis values, and of argmean/argstd on a 1D Gaussian (centre 3, sigma 2, step 0.1; atol 1e-6 and 1e-3). The task named only sum. I accept these anyway: they are test-only, stay in the same file, and serve the same concern (real asserts for this module). They raise the coverage of `process_to_scalar.py` to 93% (measured; the floor was 63%).
- **What a reader could wrongly expect**: that argmean/argstd are tested with a navigation axis. They are not. The test runs them on nav-less 1D data because, with a nav axis, both raise `AxisError` (verified on dev_agent: "axis 1 is out of bounds for array of dimension 1", process_to_scalar.py:215/242). The test does not hide that bug, and it is already filed as finding `pymodaq_data:argmean-argstd-nav-axis` (findings.jsonl:135). When that bug is fixed, a nav-axis case should be added.
- No product code changes, so there is no fix for a test to fail without: `fails_without_fix` is n/a.

## Findings

None blocking.
- Lint: `merge_gate.py lint` passed ("LINT OK ... 97 changed lines, product files only, trailers present").
- Tests: I ran the branch file as `tests/processeor_review_tmp_test.py` against dev_agent: 10 passed. Coverage of process_to_scalar.py was 93%. I deleted the temp file afterwards and `git status` was clean.
- Test-change rules (hard rule 2): no test was deleted or weakened, because the old file had no tests at all.
- Not checked: the pyqt6/pyside6 runs. They come from the handoff (717 passed on both); the PR's CI is the authoritative run.

summary: processeor_test.py goes from 0 collected tests to 10 real tests that check every scalar processor, including the asked-for cropped sum, against numpy; process_to_scalar.py coverage is now 93%, and no product code changes.
