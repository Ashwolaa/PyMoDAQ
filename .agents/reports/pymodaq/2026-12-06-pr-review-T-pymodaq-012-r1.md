verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq-012 r1 (run 2026-12-06-merge-T-pymodaq-012-r1)

Branch `agent/pymodaq/hygiene/2026-12-06`, one commit 155ffe891 (trailer `Agent-Run: 2026-12-06-run-T-pymodaq-012`), 4 files, +15/-5.

## 1. Task match and drift
- All 5 sites in the task block changed, nothing else: data.py:125 (DataScan), module_saving.py:133 (abstract) and :187 (DetectorSaver), remote_manager.py:260, scanner/utils.py:100. No reformatting of untouched lines.
- `@ser_factory.register_decorator()` on DataScan kept (data.py:122).
- `merge_gate.py lint`: `LINT OK ... 20 changed lines, product files only, trailers present` (exit 0).
- Blocking flake8 (E9,F63,F7,F82) on the branch versions of the 4 files: 0.

## 2. Correctness
- module_saving.py:200-201: `metadata` defaulted to `{}` before use at :218 (`add_det_group(..., metadata=metadata)`); same pattern as the existing subclasses at :383, :470, :640.
- The only caller of `_add_module` (module_saving.py:110, :615) passes only `where`; result identical.
- data.py:126-127: DataScan passes a fresh `[]` to `DataToExport.__init__` (pymodaq_data data.py:3651), which validates it is a list; same result.
- remote_manager.py:262-265 and scanner/utils.py:102-103: fresh lists stored on self; explicit lists still aliased as before. Callers (scanner.py:281, daq_scan.py:269, sequencer scanner.py:77, tests) always pass a list.
- No new exception paths.

## 3. Behaviour and API
- No name, order or keyword changes. Signature defaults show `None` instead of `[]`/`{}` in `inspect.signature`; effective defaults are identical. The only difference: an explicit `None` is now turned into an empty list/dict (before, DataScan raised TypeError, ScanInfo/RemoteManager stored None). No caller in packages/ passes None (Grep). Not counted as a public API change.

## 4. Tests
- Hygiene task, no bug fix: no test required (n/a). Branch test suite not run by this review (worktree stays on dev_agent); task status says local checks green: unverified here.

## 5. Docs
- No docstring changed. DetectorSaver docstring says `metadata: dict`, still accurate for the effective value.

## Findings
none

outside: packages/pymodaq_data/src/pymodaq_data/data.py:DataToExport.__init__|mutable-default | DataToExport.__init__ still has `data: List[DataWithAxes] = []` (line 3651); harmless today since it copies via the setter, unverified

summary: Replaces mutable default arguments with a None sentinel at the five planned sites in pymodaq utils (DataScan, ModuleSaver/DetectorSaver._add_module, RemoteManager, ScanInfo) with no change in effective defaults.
