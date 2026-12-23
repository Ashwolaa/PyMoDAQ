"""The device code keeps its widgets in gui/: declarations, the device thread and the Controller run without them"""
import ast
from pathlib import Path

import pymodaq.control_modules.devices as devices

DEVICES = Path(devices.__file__).parent
WIDGETS = ('qtpy.QtWidgets', 'PyQt6.QtWidgets', 'PySide6.QtWidgets', 'pymodaq.control_modules.devices.gui')


def imported_modules(path: Path) -> set[str]:
    modules = set()
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            modules |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
            if node.module == 'qtpy':
                modules |= {f'qtpy.{alias.name}' for alias in node.names}
    return modules


def test_only_gui_imports_widgets():
    offenders = {path.name: sorted(m for m in imported_modules(path) if m.startswith(WIDGETS))
                 for path in DEVICES.glob('*.py')}
    assert {name: mods for name, mods in offenders.items() if mods} == {}


def _names_a_controller(node: ast.expr) -> bool:
    """``controller``, ``ctrl``, ``self.controller``, ``self._controller``, ``device.controller``..."""
    name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ''
    return name.lstrip('_') in ('controller', 'ctrl')


def test_a_quantity_is_reached_by_name_not_as_a_controller_attribute():
    """A settings entry made a quantity has no property: ``last_value``/``write`` by name work for every quantity,
    ``getattr(controller, name)`` only for the declared ones"""
    source = DEVICES.parents[1]  # the pymodaq package
    offenders = []
    for path in source.rglob('*.py'):
        if path == DEVICES / 'controller.py':
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in ('getattr', 'setattr') and node.args and _names_a_controller(node.args[0])):
                offenders.append(f'{path.relative_to(source)}:{node.lineno}')
    assert offenders == []
