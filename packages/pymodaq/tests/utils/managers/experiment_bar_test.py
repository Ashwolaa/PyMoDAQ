"""The top of the Experiment dock: the loaded experiment, with its unsaved mark and Save, and what to load"""
import os

import pytest

from qtpy import QtCore, QtGui

from pymodaq_gui.managers.manager_base import ManagerActions
from pymodaq_gui.parameter import Parameter

from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import measurement
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.config import get_set_experiment_path
from pymodaq.utils.managers.experiment.devices import DEVICE_GROUP
from pymodaq.utils.managers.experiment.experiment_bar import ExperimentBar
from pymodaq.utils.managers.experiment.experiment_manager import EntryState, ExperimentManager

# one name per process: test workers running in parallel share the experiment folder
FIRST = f'experiment_bar_test_first_{os.getpid()}'
SECOND = f'experiment_bar_test_second_{os.getpid()}'
NEW = f'experiment_bar_test_new_{os.getpid()}'


class Probe(Device):
    params: list = []
    power = measurement(units='W')
    current = measurement(units='A')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        return None


@pytest.fixture
def manager(qtbot, monkeypatch):
    """A manager with two experiments saved, FIRST holding a probe, FIRST selected, nothing loaded; loading is
    recorded, not done"""
    monkeypatch.setattr(discovery, 'get_device_names', lambda: ['probe'])
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: Probe)
    manager = ExperimentManager()
    qtbot.addWidget(manager.mainwindow)
    folder = get_set_experiment_path()
    for name, devices in ((FIRST, ['probe']), (SECOND, [])):
        settings = Parameter.create(name='Preset', type='group', children=ExperimentManager.params)
        for device in devices:
            settings.child(DEVICE_GROUP).addNew(device)
        manager.save_entries(folder / f'{name}.xml', settings=settings)
    manager.update_action_list()
    for name in (FIRST, SECOND):  # as the manager writes them once read (reading renames the root)
        manager.update_entry(name)
        manager.save_entries(folder / f'{name}.xml')
    manager.entries_sync.set_value({'items': manager.entries, 'current': FIRST})
    manager.executed = []
    manager.execute_entry = lambda entry_path=None, **kwargs: manager.executed.append((entry_path, kwargs))
    yield manager
    manager.quit_fun()
    for name in (FIRST, SECOND, NEW):
        (folder / f'{name}.xml').unlink(missing_ok=True)


@pytest.fixture
def bar(manager, qtbot):
    bar = ExperimentBar(manager)
    qtbot.addWidget(bar.toolbar)
    bar.told = []
    bar.tell = bar.told.append
    return bar


def load(manager, name):
    """As a loading ends: the file read, set as the loaded experiment"""
    manager.set_loaded(manager.create_parameter(manager.entry_path_from_name(name)), name)


def test_nothing_loaded(bar):
    assert bar.loaded_label.text() == 'No experiment loaded'
    assert not bar.save_action.isEnabled() and not bar.reload_action.isEnabled()


def test_the_selector_is_the_manager_s_selection(bar, manager):
    assert bar.selector.currentText() == FIRST
    bar.selector.setCurrentText(SECOND)
    assert manager.entry == SECOND
    assert manager.executed == []  # selecting loads nothing


def test_load_loads_the_selected_one(bar, manager):
    bar.selector.setCurrentText(SECOND)
    bar.load_action.trigger()
    assert manager.executed == [(manager.entry_path_from_name(SECOND), {})]


def test_load_without_opening(bar, manager):
    bar.load_closed_action.trigger()
    assert manager.executed == [(manager.entry_path_from_name(FIRST), {'open_instruments': False})]


def test_the_loaded_one_its_unsaved_mark_and_save(bar, manager):
    load(manager, FIRST)
    assert bar.loaded_label.text() == FIRST and not bar.save_action.isEnabled()
    manager.loaded.child(DEVICE_GROUP).addChild({'name': 'changed', 'type': 'bool', 'value': True})  # any change
    assert bar.loaded_label.text() == f'{FIRST} *' and bar.save_action.isEnabled()
    bar.save_action.trigger()
    assert bar.loaded_label.text() == FIRST and not bar.save_action.isEnabled()


def test_an_unnamed_experiment(bar, manager):
    manager._start_unnamed()
    assert bar.loaded_label.text() == 'Unnamed experiment *'
    manager.ask_name = lambda: NEW
    bar.save_action.trigger()
    assert bar.loaded_label.text() == NEW and NEW in manager.entries


def test_reload_loads_the_loaded_one_not_the_selected_one(bar, manager):
    load(manager, FIRST)
    bar.selector.setCurrentText(SECOND)
    bar.reload_action.trigger()
    assert manager.executed == [(manager.entry_path_from_name(FIRST), {})]


def test_new_makes_an_empty_experiment_and_selects_it(bar, manager):
    load(manager, FIRST)
    manager.ask_name = lambda: NEW
    bar.new_action.trigger()
    assert NEW in manager.entries and bar.selector.currentText() == NEW
    assert manager.loaded_name == FIRST and manager.executed == []  # loaded only when asked


def test_copy_copies_the_selected_one(bar, manager):
    manager.ask_name = lambda: NEW
    bar.copy_action.trigger()
    assert NEW in manager.entries
    assert manager.entry_path_from_name(NEW).read_bytes() == manager.entry_path_from_name(FIRST).read_bytes()


def test_a_name_taken_is_refused(bar, manager):
    manager.ask_name = lambda: SECOND
    before = manager.entry_path_from_name(SECOND).read_bytes()
    bar.copy_action.trigger()
    bar.new_action.trigger()
    assert manager.entry_path_from_name(SECOND).read_bytes() == before
    assert len(bar.told) == 2 and SECOND in bar.told[0]


def test_delete_the_selected_one_once_confirmed(bar, manager):
    bar.selector.setCurrentText(SECOND)
    bar.confirm_delete = lambda name: False
    bar.delete_action.trigger()
    assert SECOND in manager.entries
    bar.confirm_delete = lambda name: True
    bar.delete_action.trigger()
    assert SECOND not in manager.entries


def test_the_loaded_one_is_not_deleted(bar, manager):
    load(manager, FIRST)
    bar.confirm_delete = lambda name: True
    bar.delete_action.trigger()
    assert FIRST in manager.entries and bar.told and FIRST in bar.told[0]


# ── The same buttons as the manager's window ─────────────────────────────────


def test_the_buttons_look_like_the_window_s(bar, manager):
    for action, name in ((bar.new_action, ManagerActions.NEW), (bar.copy_action, ManagerActions.COPY),
                         (bar.delete_action, ManagerActions.DELETE), (bar.save_action, ManagerActions.SAVE),
                         (bar.load_action, ManagerActions.EXECUTE)):
        assert action.icon().cacheKey() == manager.get_action(name).icon().cacheKey(), action.text()
    assert bar.reload_action.text() == 'Reload in the Dashboard'


def test_load_without_opening_is_under_load(bar):
    assert bar.load_button.defaultAction() is bar.load_action
    assert bar.load_button.menu().actions() == [bar.load_closed_action]


# ── Colours in the lists: how an experiment differs from its file ────────────


def look(combo, name):
    """(state tooltip, bold, coloured) of *name* in *combo*'s list"""
    index = combo.findText(name)
    font = combo.itemData(index, QtCore.Qt.ItemDataRole.FontRole)
    return (combo.itemData(index, QtCore.Qt.ItemDataRole.ToolTipRole), bool(font and font.bold()),
            combo.itemData(index, QtCore.Qt.ItemDataRole.ForegroundRole) is not None)


def test_nothing_loaded_nothing_marked(bar, manager):
    assert manager.entry_state(FIRST) is None and manager.entry_state(SECOND) is None
    assert look(bar.selector, FIRST) == (None, False, False)


def test_the_loaded_one_unchanged_settings_changed_instruments_changed(bar, manager):
    load(manager, FIRST)
    assert manager.entry_state(FIRST) == EntryState.SAVED
    assert look(bar.selector, FIRST)[1:] == (True, True)  # bold, coloured
    window_list = manager.get_action_list()
    assert look(window_list, FIRST) == look(bar.selector, FIRST)  # every list synced to the manager

    manager.set_device_in_use('probe_00/power', False)  # a tick: the same instruments would load
    assert manager.entry_state(FIRST) == EntryState.SETTINGS
    manager.add_device_entry('probe', title='other', controller_id=3)
    assert manager.entry_state(FIRST) == EntryState.INSTRUMENTS
    assert 'instruments' in look(bar.selector, FIRST)[0]
    manager.save_loaded()
    assert manager.entry_state(FIRST) == EntryState.SAVED
    assert manager.entry_state(SECOND) is None


def test_an_experiment_edited_in_the_window_not_loaded(bar, manager):
    load(manager, FIRST)
    bar.selector.setCurrentText(SECOND)
    manager.settings.child(DEVICE_GROUP).addNew('probe')  # edited in the window
    assert manager.entry_state(SECOND) == EntryState.INSTRUMENTS
    assert look(bar.selector, SECOND)[1:] == (False, True)  # not bold: not loaded


def test_the_closed_box_shows_its_experiment_as_the_list_does(bar, manager):
    load(manager, FIRST)
    manager.set_device_in_use('probe_00/power', False)
    text = QtGui.QPalette.ColorRole.ButtonText
    colour = bar.selector.itemData(bar.selector.findText(FIRST), QtCore.Qt.ItemDataRole.ForegroundRole).color()
    assert bar.selector.currentText() == FIRST
    assert bar.selector.palette().color(text) == colour and bar.selector.font().bold()
    assert bar.selector.view().palette().color(text) != colour  # the other names stay plain
    bar.selector.setCurrentText(SECOND)
    assert bar.selector.palette().color(text) != colour and not bar.selector.font().bold()


def test_the_load_list_loads_the_one_chosen_and_selects_it(bar, manager):
    menu = bar.load_list_menu
    menu.aboutToShow.emit()  # filled as it opens: the experiments there are then
    names = [action.text() for action in menu.actions()]
    assert FIRST in names and SECOND in names
    next(action for action in menu.actions() if action.text() == SECOND).trigger()
    assert manager.entry == SECOND
    assert manager.executed == [(manager.entry_path_from_name(SECOND), {})]
