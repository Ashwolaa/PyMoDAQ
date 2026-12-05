# Scan: pymodaq_scripting
path: packages/pymodaq_scripting/src/pymodaq_scripting   tree: eaeb8043f96f
tools: ruff 0.17.5, vulture 2.16, radon 6.0.1, jscpd 5.4.3

## ruff (12 findings, repo config)
### Bug risk (0)
- none
### Unused imports (0)
- none
### Simplifications (0)
- none
### Style, counted only (12; per rule: findings / files)
- I001: 4 / 4
- UP037: 4 / 1
- W292: 4 / 4

## vulture (4 findings at >= 60% confidence)
### >= 80% confidence (3)
- packages/pymodaq_scripting/src/pymodaq_scripting/devices.py:13 unused import 'DataActuator' (90%)
- packages/pymodaq_scripting/src/pymodaq_scripting/utils.py:18 unused import 'DataActuator' (90%)
- packages/pymodaq_scripting/src/pymodaq_scripting/utils.py:167 unused variable 'parameter' (100%)
### 60-79% confidence, counted per file (mostly public API seen as unused)
- packages/pymodaq_scripting/src/pymodaq_scripting/examples/simple_script.py: 1

## radon cyclomatic complexity, rank C or worse (0)
- none

## jscpd duplication (ignoring **/resources/material_icons/resources/**): 4.01% of lines, 2 clones
- packages/pymodaq_scripting/src/pymodaq_scripting/devices.py:99-120 = packages/pymodaq_scripting/src/pymodaq_scripting/devices.py:172-193 (22 lines)
- packages/pymodaq_scripting/src/pymodaq_scripting/utils.py:203-211 = packages/pymodaq_scripting/src/pymodaq_scripting/utils.py:215-223 (9 lines)
sha256: 165d445df342afc4
(scanned at commit 92adfb700; not part of the hash)
