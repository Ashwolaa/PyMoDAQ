# Scan: pymodaq_utils
path: packages/pymodaq_utils/src/pymodaq_utils   tree: f173e413aab8
tools: ruff 0.17.5, vulture 2.16, radon 6.0.1, jscpd 5.4.3

## ruff (196 findings, repo config)
### Bug risk (6)
- packages/pymodaq_utils/src/pymodaq_utils/array_manipulation.py:149 B006 Do not use mutable data structures for argument defaults
- packages/pymodaq_utils/src/pymodaq_utils/factory.py:29 B024 `ObjectFactory` is an abstract base class, but it has no abstract methods or properties
- packages/pymodaq_utils/src/pymodaq_utils/math_utils.py:606 B006 Do not use mutable data structures for argument defaults
- packages/pymodaq_utils/src/pymodaq_utils/utils.py:464 B006 Do not use mutable data structures for argument defaults
- packages/pymodaq_utils/src/pymodaq_utils/utils.py:481 B006 Do not use mutable data structures for argument defaults
- packages/pymodaq_utils/src/pymodaq_utils/utils.py:517 B006 Do not use mutable data structures for argument defaults
### Unused imports (9)
- packages/pymodaq_utils/src/pymodaq_utils/__init__.py:37 F401 `pymodaq_utils.serialize.serializer.SERIALIZABLE` imported but unused; consider removing, adding to `__all__`, or using a redundant alias
- packages/pymodaq_utils/src/pymodaq_utils/__init__.py:37 F401 `pymodaq_utils.serialize.serializer.SerializableFactory` imported but unused; consider removing, adding to `__all__`, or using a redundant alias
- packages/pymodaq_utils/src/pymodaq_utils/abstract.py:12 F401 `abc.abstractmethod` imported but unused
- packages/pymodaq_utils/src/pymodaq_utils/serialize/factory.py:3 F401 `serializall.factory.SERIALIZABLE` imported but unused
- packages/pymodaq_utils/src/pymodaq_utils/serialize/factory.py:3 F401 `serializall.factory.SerializableBase` imported but unused
- packages/pymodaq_utils/src/pymodaq_utils/serialize/factory.py:3 F401 `serializall.factory.SerializableFactory` imported but unused
- packages/pymodaq_utils/src/pymodaq_utils/serialize/serializer.py:3 F401 `serializall.factory.SERIALIZABLE` imported but unused
- packages/pymodaq_utils/src/pymodaq_utils/serialize/serializer.py:3 F401 `serializall.factory.SerializableBase` imported but unused
- packages/pymodaq_utils/src/pymodaq_utils/serialize/serializer.py:3 F401 `serializall.factory.SerializableFactory` imported but unused
### Simplifications (4)
- packages/pymodaq_utils/src/pymodaq_utils/packages.py:155 F541 f-string without any placeholders
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/readme.py:279 SIM102 Use a single `if` statement instead of nested `if` statements
- packages/pymodaq_utils/src/pymodaq_utils/utils.py:648 SIM103 Return the condition directly
- packages/pymodaq_utils/src/pymodaq_utils/utils.py:709 SIM103 Return the condition `bool(key in dict_tmp and dict_tmp[key] == value)` directly
### Style, counted only (177; per rule: findings / files)
- I001: 26 / 23
- UP006: 57 / 9
- UP009: 6 / 6
- UP034: 1 / 1
- UP035: 21 / 12
- UP045: 30 / 5
- W291: 15 / 3
- W292: 3 / 3
- W293: 18 / 3

## vulture (145 findings at >= 60% confidence)
### >= 80% confidence (4)
- packages/pymodaq_utils/src/pymodaq_utils/safe_pickle.py:53 unused variable 'pid' (100%)
- packages/pymodaq_utils/src/pymodaq_utils/serialize/serializer_legacy.py:13 unused import 'Axis' (90%)
- packages/pymodaq_utils/src/pymodaq_utils/serialize/serializer_legacy.py:13 unused import 'DataToExport' (90%)
- packages/pymodaq_utils/src/pymodaq_utils/serialize/serializer_legacy.py:13 unused import 'DataWithAxes' (90%)
### 60-79% confidence, counted per file (mostly public API seen as unused)
- packages/pymodaq_utils/src/pymodaq_utils/__init__.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/abstract.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/array_manipulation.py: 7
- packages/pymodaq_utils/src/pymodaq_utils/categorizing.py: 3
- packages/pymodaq_utils/src/pymodaq_utils/config.py: 7
- packages/pymodaq_utils/src/pymodaq_utils/enums.py: 2
- packages/pymodaq_utils/src/pymodaq_utils/environment.py: 2
- packages/pymodaq_utils/src/pymodaq_utils/factory.py: 3
- packages/pymodaq_utils/src/pymodaq_utils/help.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/logger.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/math_utils.py: 21
- packages/pymodaq_utils/src/pymodaq_utils/mysocket.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/packages.py: 5
- packages/pymodaq_utils/src/pymodaq_utils/plugin_testing.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/contract.py: 2
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/platforms.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/readme.py: 6
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/rules.py: 2
- packages/pymodaq_utils/src/pymodaq_utils/resources/hatch_build_plugins.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/safe_pickle.py: 4
- packages/pymodaq_utils/src/pymodaq_utils/serialize/mysocket.py: 3
- packages/pymodaq_utils/src/pymodaq_utils/serialize/serializer_legacy.py: 24
- packages/pymodaq_utils/src/pymodaq_utils/serialize/utils.py: 5
- packages/pymodaq_utils/src/pymodaq_utils/singleton.py: 1
- packages/pymodaq_utils/src/pymodaq_utils/units.py: 10
- packages/pymodaq_utils/src/pymodaq_utils/utils.py: 25

## radon cyclomatic complexity, rank C or worse (30)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/rules.py:690 check_extension_source F(65)
- packages/pymodaq_utils/src/pymodaq_utils/utils.py:68 _literal_value F(42)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/rules.py:495 check_plugin_source E(38)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/rules.py:253 check_python_code D(28)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/rules.py:306 check_pyproject D(27)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/rules.py:606 _check_deprecated_api D(27)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/rules.py:393 check_leftovers D(24)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/platforms.py:159 update_pyproject_classifiers D(21)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/rules.py:569 _check_move_source D(21)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py:147 check_package_layout C(18)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py:221 check_move_class C(18)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/readme.py:122 parse_sections C(18)
- packages/pymodaq_utils/src/pymodaq_utils/config.py:539 BaseConfig._reconcile_files C(16)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py:443 PluginReport.format C(16)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py:579 resolve_file C(16)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py:631 main C(16)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/platforms.py:256 windows_only_files C(16)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py:380 check_plugin_module C(14)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/platforms.py:216 _imported_files C(14)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/readme.py:202 _bullets C(14)
- packages/pymodaq_utils/src/pymodaq_utils/utils.py:135 _literal_array C(14)
- packages/pymodaq_utils/src/pymodaq_utils/config.py:753 Config.__call__ C(13)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py:290 _is_environmental C(13)
- packages/pymodaq_utils/src/pymodaq_utils/utils.py:480 recursive_find_expr_in_files C(13)
- packages/pymodaq_utils/src/pymodaq_utils/categorizing.py:14 categorize_items C(12)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py:493 check_plugin_package C(12)
- packages/pymodaq_utils/src/pymodaq_utils/logger.py:17 set_logger C(11)
- packages/pymodaq_utils/src/pymodaq_utils/packages.py:99 get_pypi_pymodaq C(11)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/checks.py:537 resolve_target C(11)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/scaffold.py:321 create_instrument C(11)

## jscpd duplication (ignoring **/resources/material_icons/resources/**): 1.65% of lines, 12 clones
- packages/pymodaq_utils/src/pymodaq_utils/math_utils.py:396-410 = packages/pymodaq_utils/src/pymodaq_utils/math_utils.py:416-429 (15 lines)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/scaffold.py:113-127 = packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/scaffold.py:244-258 (15 lines)
- packages/pymodaq_utils/src/pymodaq_utils/mysocket.py:54-67 = packages/pymodaq_utils/src/pymodaq_utils/serialize/mysocket.py:67-80 (14 lines)
- packages/pymodaq_utils/src/pymodaq_utils/math_utils.py:416-427 = packages/pymodaq_utils/src/pymodaq_utils/math_utils.py:435-446 (12 lines)
- packages/pymodaq_utils/src/pymodaq_utils/array_manipulation.py:79-88 = packages/pymodaq_utils/src/pymodaq_utils/array_manipulation.py:102-112 (10 lines)
- packages/pymodaq_utils/src/pymodaq_utils/math_utils.py:326-335 = packages/pymodaq_utils/src/pymodaq_utils/math_utils.py:358-367 (10 lines)
- packages/pymodaq_utils/src/pymodaq_utils/math_utils.py:439-448 = packages/pymodaq_utils/src/pymodaq_utils/math_utils.py:458-467 (10 lines)
- packages/pymodaq_utils/src/pymodaq_utils/packages.py:158-167 = packages/pymodaq_utils/src/pymodaq_utils/utils.py:759-768 (10 lines)
- packages/pymodaq_utils/src/pymodaq_utils/utils.py:717-726 = packages/pymodaq_utils/src/pymodaq_utils/utils.py:737-746 (10 lines)
- packages/pymodaq_utils/src/pymodaq_utils/enums.py:12-20 = packages/pymodaq_utils/src/pymodaq_utils/enums.py:27-35 (9 lines)
- packages/pymodaq_utils/src/pymodaq_utils/array_manipulation.py:139-145 = packages/pymodaq_utils/src/pymodaq_utils/array_manipulation.py:276-282 (7 lines)
- packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/scaffold.py:58-64 = packages/pymodaq_utils/src/pymodaq_utils/plugin_tools/scaffold.py:206-212 (7 lines)
sha256: 0fa903fd4925ea85
(scanned at commit 191236e9f; not part of the hash)
