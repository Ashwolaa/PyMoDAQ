import pytest
import toml
from qtpy import QtGui, QtWidgets

from pymodaq_gui.managers.toolbar_extras import ToolbarExtras

from pymodaq.control_modules.row_preferences import remember_pins


class Memory:
    """A configuration in memory"""

    def __init__(self, content=None):
        self.content = content or {}

    def __call__(self, *path):
        value = self.content
        for key in path:
            value = value[key]
        return value

    def __setitem__(self, path, value):
        node = self.content
        for key in path[:-1]:
            node = node.setdefault(key, {})
        node[path[-1]] = value


@pytest.mark.parametrize('title', ['Delay stage', 'C:\\x', 'A\\delay', 'A "x"', '50%', 'a.b]"c'])
def test_pins_survive_the_configuration_file_whatever_the_title(qtbot, title):
    def make_extras(config):
        toolbar = QtWidgets.QToolBar()
        qtbot.addWidget(toolbar)
        extras = ToolbarExtras(toolbar)
        extras.add_action('save', QtGui.QAction('Save', toolbar))
        remember_pins(extras, config, title)
        return extras

    config = Memory()
    make_extras(config).set_pinned('save', False)
    assert not make_extras(Memory(toml.loads(toml.dumps(config.content)))).is_pinned('save')
