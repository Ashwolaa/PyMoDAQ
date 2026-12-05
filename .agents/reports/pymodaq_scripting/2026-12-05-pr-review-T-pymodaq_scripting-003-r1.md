verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq_scripting-003 r1 (run 2026-12-05-merge-T-pymodaq_scripting-003-r1)
Branch agent/pymodaq_scripting/docs/2026-12-05 (768c2df25), diff vs dev_agent: 4 files, +13/-5.

## Task match and drift
- `merge_gate.py lint`: LINT OK (18 changed lines, product files only, trailers present).
- docs/automodule.py:16 adds "pymodaq_scripting" to the apidoc list, as asked.
- docs/automodule.py:9-10 adds `EXCLUDED["pymodaq_scripting"] = ["examples"]`: not a duplicate-warning case as the task
  anticipated, but the examples connect to LECO on import and hang autodoc (handoff: >9 min). Same mechanism, same file;
  `module_path / "examples"` is passed to sphinx-apidoc as an exclude path. Justified, in scope.
- docs/src/api/api_doc.rst:17 toctree line added, as asked. CI docs job runs `install-packages.py` then `automodule.py`
  (.github/workflows/compile-doc.yml:31,39), so the page is generated there; generated apidoc not committed.
- docs/src/user_folder/scripting.rst:13, 44-45 edited (named lines); 48-50 new paragraph = the shared-future note the
  task asks for (inserted lines, no untouched line reformatted). Scan example 159-182 unchanged (see below).
- packages/pymodaq_scripting/src/pymodaq_scripting/devices.py:22-23: docstring only, keeps "four", names the four calls.
- No behaviour change, no public name touched.

## Correctness of claims (verified)
- Shared future: utils.py move_home/move_abs/move_rel/stop_move each assign `self._move_done_future`; set_move_done
  resolves only the current one, so a replaced future never completes. Note at scripting.rst:48-50 is accurate.
- scripting.rst:44: grab -> Optional[list], stop_grab/set_settings/sign_out -> None (devices.py:107,150,166,180,224):
  "return no future" correct; get_scripting_devices returns a dict (devices.py:238) correct.
- scripting.rst:13: `coordinator` is a console_scripts entry point of pyleco (pyleco.coordinators.coordinator:main),
  checked with importlib.metadata in [tools].env.
- DataRaw note deliberately not added: correct deviation. Checked: with only pymodaq_scripting imported (no pymodaq),
  `SerializableFactory().get_type_from_str('DataActuator')` raises `ValueError: Unknown type 'DataActuator'`, so the
  plan's "a move resolves to DataRaw" claim would have been false. Already filed (findings.jsonl:78).
- Scan example: arithmetic checked offline with DataRaw (no pymodaq): `base + Q_('90°')` works, count = 10,
  `.value()` exists. LECO round trip unverified (not run). Leaving it unchanged is acceptable; but see outside line.

## Tests
Docs-only change: n/a. Docs build warnings: specialist reports none added (unverified by me; CI docs job will show).

## Findings
none blocking.

outside: docs/src/user_folder/scripting.rst:A Complete Scan Script | scan example never imports pymodaq, so per findings.jsonl:78 the DataActuator reply may fail to decode and `move_abs(...).result()` hang (unverified end to end)

summary: Wires pymodaq_scripting into the generated API reference (examples excluded since they connect to LECO on import) and corrects the scripting guide and Actuator docstring on futures and the coordinator command; docs only.
