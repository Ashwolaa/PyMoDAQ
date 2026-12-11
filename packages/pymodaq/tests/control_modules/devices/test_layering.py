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
