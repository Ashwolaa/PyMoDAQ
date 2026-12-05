verdict: approve
public_api: yes
behaviour_change: yes
fails_without_fix: yes

# PR review T-pymodaq_data-002 r1
Branch: agent/pymodaq_data/hygiene/2026-12-05-unhandled-ufunc-operand, diff vs dev_agent (3 files, +19/-3).

## Conditions (plan section T-pymodaq_data-002)
- numpy_func.py:47 now `raise NotImplementedError(f'Unsupported operand type: ...') from err`: met.
- data.py:1217-1220 wraps only the `process_arguments_for_ufuncs` call, catches only NotImplementedError, returns NotImplemented: met.
- data.py:1213 (`raise NotImplementedError` for unhandled ufunc names) untouched: met.
- Test added (data_test.py:1993 `TestNumpyUfunc.test_unhandled_operand`), only additions in tests: met.
- merge_gate lint: `LINT OK, 22 changed lines, product files only, trailers present` (rc 0).
- No drive-by edits, no reformatting of untouched lines.

## Correctness
- Only caller of `process_arguments_for_ufuncs` in packages/ is data.py:1217 (grep). Old code returned the
  NotImplementedError class, so `zip(*elts)` raised `TypeError: type object is not iterable`; new code makes numpy
  raise `TypeError: operand type(s) all returned NotImplemented`. Exception type for users of `np.add(dwa, x)` and
  `dwa + x` (NDArrayOperatorsMixin) stays TypeError; the message changes and numpy now lets the other operand's
  `__array_ufunc__` handle the op (the intended protocol).
- `raise ... from err` keeps the original cause in the chain.

## Public API / behaviour (sends to human, not a defect)
- packages/pymodaq_data/src/pymodaq_data/numpy_func.py:47 `process_arguments_for_ufuncs` is a public name (no underscore): on an unsupported operand it now raises NotImplementedError instead of returning the class. No in-repo caller other than data.py; plugin use unverified. Old return value was a bug (an exception class used as data).
- packages/pymodaq_data/src/pymodaq_data/data.py:1220 TypeError message for unsupported operands changes (type unchanged).

## Tests
- Branch data_test.py copied as data_review_tmp_test.py and run against dev_agent code (TestNumpyUfunc, Python 3.14 venv, offscreen):
  `test_unhandled_operand` FAILS (`DID NOT RAISE NotImplementedError`), other 9 pass. File deleted, git status clean.
- Assertions are exact: raises NotImplementedError, `__array_ufunc__(...) is NotImplemented`, raises TypeError.
- Passing on branch code: unverified locally (branch not checked out); the PR CI covers it under pyqt6 + pyside6.

## Docs
- packages/pymodaq_data/src/pymodaq_data/numpy_func.py:21 docstring does not mention the new NotImplementedError (no wrong claim, just missing; optional).

summary: Unsupported ufunc operands on DataBase now make `__array_ufunc__` return NotImplemented (numpy raises its standard TypeError) instead of the helper returning the NotImplementedError class; adds a regression test that fails on the old code.
