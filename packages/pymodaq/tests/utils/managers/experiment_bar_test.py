"""The top of the Experiment dock: the loaded experiment, with its unsaved mark and Save, and what to load"""
import os

import pytest

from pymodaq_gui.parameter import Parameter

from pymodaq.utils.config import get_set_experiment_path
from pymodaq.utils.managers.experiment.devices import DEVICE_GROUP
from pymodaq.utils.managers.experiment.experiment_bar import ExperimentBar
from pymodaq.utils.managers.experiment.experiment_manager import ExperimentManager

# one name per process: test workers running in parallel share the experiment folder
FIRST = f'experiment_bar_test_first_{os.getpid()}'
SECOND = f'experiment_bar_test_second_{os.getpid()}'
NEW = f'experiment_bar_test_new_{os.getpid()}'


@pytest.fixture
def manager(qtbot):
    """A manager with two experiments saved, FIRST selected, nothing loaded; loading is recorded, not done"""
    manager = ExperimentManager()
    qtbot.addWidget(manager.mainwindow)
    folder = get_set_experiment_path()
    for name in (FIRST, SECOND):
        manager.save_entries(folder / f'{name}.xml',
                             settings=Parameter.create(name='Preset', type='group', children=ExperimentManager.params))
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
