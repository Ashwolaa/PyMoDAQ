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
from pymodaq.utils.managers.experiment.experiment_preview import experiment_summary
from pymodaq.utils.managers.modules.utils import ModuleType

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

    def read(self, names):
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


def test_save_a_copy_of_the_loaded_one_stays_on_it(bar, manager):
    load(manager, FIRST)
    manager.ask_name = lambda: NEW
    bar.save_copy_action.trigger()
    assert manager.entry_path_from_name(NEW).read_bytes() == manager.entry_path_from_name(FIRST).read_bytes()
    assert NEW in manager.entries and (manager.loaded_name, manager.entry) == (FIRST, FIRST)


@pytest.mark.parametrize('where', ['dock', 'window'])
def test_save_the_loaded_one_as_another_goes_on_with_it(bar, manager, where):
    load(manager, FIRST)
    renamed = []
    manager.loaded_renamed.connect(lambda *names: renamed.append(names))
    tree = manager.loaded
    init_of(tree).setValue(False)
    if where == 'dock':
        manager.ask_name = lambda: NEW
        bar.save_as_action.trigger()
    else:
        manager.save_as(NEW)
    assert manager.loaded is tree and manager.settings is tree  # the same instruments, nothing read again
    assert (manager.loaded_name, manager.entry, manager.applied_entry_name) == (NEW, NEW, NEW)
    assert bar.loaded_label.text() == NEW and not manager.has_unsaved_loaded()
    assert in_file(manager, NEW) is False and in_file(manager, FIRST) is True  # the former one as it was saved
    assert renamed == [(FIRST, NEW)]


def test_the_save_actions_are_greyed_while_another_one_is_selected(bar, manager):
    saves = (bar.save_action, bar.save_as_action, bar.save_copy_action)
    assert not any(action.isEnabled() for action in saves)
    assert all('No experiment is loaded' in action.toolTip() for action in saves)
    load(manager, FIRST)
    assert [action.isEnabled() for action in saves] == [False, True, True]  # nothing to save
    assert 'no unsaved changes' in bar.save_action.toolTip()
    init_of(manager.loaded).setValue(False)
    assert all(action.isEnabled() and FIRST in action.toolTip() for action in saves)
    bar.selector.setCurrentText(SECOND)
    assert not any(action.isEnabled() for action in saves)
    assert all(f'select {FIRST} to save it' in action.toolTip() for action in saves)
    bar.selector.setCurrentText(FIRST)
    assert all(action.isEnabled() for action in saves)


def test_an_experiment_without_a_name_can_always_be_saved(bar, manager):
    manager._start_unnamed()
    assert bar.save_action.isEnabled() and bar.save_as_action.isEnabled() and not bar.save_copy_action.isEnabled()
    manager.ask_name = lambda: NEW
    bar.save_as_action.trigger()
    assert manager.loaded_name == NEW


def test_nothing_is_saved_over_the_loaded_one(bar, manager):
    load(manager, FIRST)
    before = manager.entry_path_from_name(FIRST).read_bytes()
    manager.tell = bar.told.append
    bar.selector.setCurrentText(SECOND)
    assert manager.save_as(FIRST, bypass_dialog=True) is False
    assert manager.save_copy_as(FIRST, bypass_dialog=True) is False
    manager.create_entry(FIRST, bypass_dialog=True)
    assert manager.entry_path_from_name(FIRST).read_bytes() == before
    assert len(bar.told) == 3 and manager.entry == SECOND


def test_another_name_of_the_loaded_one_s_file_is_refused_too(bar, manager):
    """'Foo' for 'foo' where the file system ignores the case (Windows)"""
    manager.entry_path_from_name(NEW).symlink_to(manager.entry_path_from_name(FIRST))
    load(manager, FIRST)
    manager.tell = bar.told.append
    before = manager.entry_path_from_name(FIRST).read_bytes()
    bar.selector.setCurrentText(SECOND)
    assert manager.save_as(NEW, bypass_dialog=True) is False
    assert manager.entry_path_from_name(FIRST).read_bytes() == before and len(bar.told) == 1

    bar.selector.setCurrentText(FIRST)
    init_of(manager.loaded).setValue(False)
    assert manager.save_as(NEW, bypass_dialog=True)  # the loaded one itself: a save
    assert manager.loaded_name == FIRST and not manager.has_unsaved_loaded()


def test_a_name_taken_is_refused(bar, manager):
    load(manager, FIRST)
    manager.ask_name = lambda: SECOND
    before = manager.entry_path_from_name(SECOND).read_bytes()
    bar.save_as_action.trigger()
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
    for action, name in ((bar.new_action, ManagerActions.NEW), (bar.save_as_action, ManagerActions.SAVE_AS),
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


# ── What the selected experiment would load, and its edition ─────────────────

def lines_of(preview):
    """The texts of the preview's lines, a device's rows after it"""
    lines = []
    for index in range(preview.tree.topLevelItemCount()):
        item = preview.tree.topLevelItem(index)
        lines.append([item.text(column) for column in range(4)])
        lines += [item.child(row).text(0) for row in range(item.childCount())]
    return lines


def test_the_selected_experiment_shows_what_it_would_load(bar, manager):
    assert not bar.preview.isHidden()
    assert lines_of(bar.preview) == [['probe_00', 'probe', '0', 'opened'], 'Rows: Power, Current']
    bar.selector.setCurrentText(SECOND)
    assert 'is empty' in bar.preview.heading.text() and lines_of(bar.preview) == []


def test_the_loaded_experiment_has_no_preview(bar, manager):
    load(manager, FIRST)
    assert bar.preview.isHidden()
    bar.selector.setCurrentText(SECOND)
    assert not bar.preview.isHidden() and SECOND in bar.preview.heading.text()
    bar.selector.setCurrentText(FIRST)
    assert bar.preview.isHidden()


def test_the_preview_follows_an_edit_in_the_window(bar, manager):
    [entry] = manager.settings.child(DEVICE_GROUP).children()
    entry.child('quantities', 'power').setValue(False)
    entry.child('info', 'init').setValue(False)
    assert lines_of(bar.preview) == [['probe_00', 'probe', '0', 'left closed'], 'Rows: Current']


def test_a_plugin_not_installed_is_told(bar, manager, monkeypatch):
    monkeypatch.setattr(discovery, 'get_device_names', lambda: [])
    bar.refresh()
    assert lines_of(bar.preview)[0][3] == 'plugin not installed'
    assert '1 with a problem' in bar.preview.heading.text()


def test_legacy_modules_a_master_then_its_slaves(manager):
    settings = manager._empty_experiment()
    for name, status, number in (('Theta', 'Slave', 7), ('Other', 'Master', 3), ('Xaxis', 'Master', 7),
                                 ('Lost', 'Slave', 9)):
        settings.child(ModuleType.Actuator.value).addNew(('Mock', 'Mock'))
        entry = settings.child(ModuleType.Actuator.value).children()[-1]
        entry.child('name').setValue(name)
        entry.child('controller', 'controller_status').setValue(status)
        entry.child('controller', 'controller_ID').setValue(number)
    entry.child('info', 'type').setValue('Gone')
    summary = experiment_summary(settings)
    assert [(module.title, module.slave, module.master) for module in summary] == [
        ('Other', False, None), ('Xaxis', False, None), ('Theta', True, 'Xaxis'), ('Lost', True, None)]
    assert [module.problem for module in summary] == ['', '', '', 'plugin not installed']
    assert summary[0].plugin == 'DAQ_Move / Mock'


def test_an_entry_that_cannot_be_read_is_listed(manager):
    settings = manager._empty_experiment()
    settings.child(ModuleType.Detector.value).addChild({'title': 'Broken', 'name': 'det00', 'type': 'group'})
    [broken] = experiment_summary(settings)
    assert (broken.title, broken.problem) == ('Broken', 'cannot be read')


def test_edit_opens_the_window_on_the_selected_one_not_loaded(bar, manager):
    bar.edit_action.trigger()
    assert manager.mainwindow.isVisible() and manager.settings_tree.isEnabled()
    load(manager, FIRST)  # edited in the dock from now on
    assert not bar.edit_action.isEnabled() and not manager.settings_tree.isEnabled()
    bar.selector.setCurrentText(SECOND)
    assert bar.edit_action.isEnabled() and manager.settings_tree.isEnabled()


@pytest.mark.parametrize('answer, loaded, in_file', [('save', True, False), ('discard', True, True),
                                                     ('cancel', False, True)])
def test_loading_an_experiment_edited_in_the_window_asks_first(manager, monkeypatch, answer, loaded, in_file):
    """Its file is what is loaded: the edits not saved were lost without a word"""
    del manager.execute_entry  # the real one
    asked, executed = [], []
    monkeypatch.setattr(manager, 'ask_unsaved_loaded', lambda name, action: asked.append(name) or answer)
    monkeypatch.setattr(manager, 'can_execute_entry', lambda: True)
    monkeypatch.setattr(manager, '_execute_entry', lambda path, **kwargs: executed.append(kwargs['asked']) or True)
    path = manager.entry_path_from_name(FIRST)

    manager.settings.child(DEVICE_GROUP).children()[0].child('info', 'init').setValue(False)
    manager.execute_entry(path)
    assert asked == [FIRST]
    assert executed == ([True] if loaded else [])  # one question, not two
    assert manager.create_parameter(path).child(DEVICE_GROUP).children()[0]['info', 'init'] == in_file

    if loaded:
        manager.execute_entry(path)  # nothing edited since: no question
        assert asked == [FIRST]


# ── Unsaved edits of the window: never dropped without a question ────────────

@pytest.fixture
def edited(bar, manager, monkeypatch):
    """The manager with FIRST edited in the window, not saved; ``answer`` is given to each question, kept in
    ``asked``"""
    manager.asked, manager.answer = [], 'cancel'
    monkeypatch.setattr(manager, 'ask_unsaved_loaded',
                        lambda name, action: manager.asked.append((name, action)) or manager.answer)
    init_of(manager.settings).setValue(False)
    assert manager.has_unsaved_shown()
    return manager


def init_of(settings):
    return settings.child(DEVICE_GROUP).children()[0].child('info', 'init')


def in_file(manager, name=FIRST):
    return init_of(manager.create_parameter(manager.entry_path_from_name(name))).value()


def test_selecting_another_one_can_be_cancelled(edited, bar, qtbot):
    bar.selector.setCurrentText(SECOND)
    qtbot.waitUntil(lambda: bar.selector.currentText() == FIRST, timeout=1000)
    assert edited.asked == [(FIRST, f'selecting {SECOND}')]
    assert edited.entry == FIRST and bar.selector.currentText() == FIRST
    assert edited.get_action_list().currentText() == FIRST  # the window's list too
    assert init_of(edited.settings).value() is False and in_file(edited) is True  # the edits are still there

    bar.selector.setCurrentText(SECOND)  # asked again, not stuck
    assert len(edited.asked) == 2


@pytest.mark.parametrize('answer, kept', [('save', True), ('discard', False)])
def test_selecting_another_one_saves_or_discards(edited, bar, answer, kept):
    edited.answer = answer
    bar.selector.setCurrentText(SECOND)
    assert edited.entry == SECOND and bar.selector.currentText() == SECOND
    assert in_file(edited) is not kept  # 'init' was edited to False
    bar.selector.setCurrentText(FIRST)
    assert init_of(edited.settings).value() is not kept
    assert len(edited.asked) == 1  # nothing edited since


def test_loading_another_one_asks_too(edited):
    del edited.execute_entry  # the real one
    edited.can_execute_entry = lambda: True
    executed = []
    edited._execute_entry = lambda path, **kwargs: executed.append(path.stem) or True
    edited.execute_entry(edited.entry_path_from_name(SECOND))
    assert executed == [] and edited.entry == FIRST and len(edited.asked) == 1
    edited.answer = 'discard'
    edited.execute_entry(edited.entry_path_from_name(SECOND))
    assert executed == [SECOND] and edited.entry == SECOND and len(edited.asked) == 2


def test_a_script_loading_one_is_not_asked(edited):
    del edited.execute_entry
    edited.can_execute_entry = lambda: True
    edited._execute_entry = lambda path, **kwargs: True
    edited.execute_entry(edited.entry_path_from_name(SECOND), interactive=False)
    assert edited.asked == [] and edited.entry == SECOND


def test_a_new_one_asks_and_never_writes_over_the_one_edited(edited):
    edited.create_entry(NEW, bypass_dialog=True)
    assert NEW not in edited.entries and init_of(edited.settings).value() is False
    edited.answer = 'save'
    edited.create_entry(NEW, bypass_dialog=True)
    assert edited.entry == NEW and len(edited.asked) == 2
    assert in_file(edited) is False  # FIRST saved with its edits, not emptied


def test_a_new_one_without_a_name_shows_the_selected_one_again(manager, monkeypatch):
    from qtpy import QtWidgets
    monkeypatch.setattr(QtWidgets.QInputDialog, 'getText', lambda *args, **kwargs: ('', False))
    manager.create_entry()
    assert manager.entry == FIRST and len(manager.settings.child(DEVICE_GROUP).children()) == 1


def test_a_copy_leaves_the_edits_where_they_are(edited):
    edited.save_copy_as(NEW, bypass_dialog=True)
    assert edited.asked == [] and edited.entry == FIRST and edited.has_unsaved_shown()
    assert in_file(edited, NEW) is False and in_file(edited) is True


def test_save_as_takes_the_edits_without_a_question(edited):
    edited.save_as(NEW, bypass_dialog=True)
    assert edited.asked == [] and edited.entry == NEW
    assert in_file(edited, NEW) is False and in_file(edited) is True


def test_the_loaded_one_is_not_deleted_from_the_window(manager):
    told = []
    manager.tell = told.append
    load(manager, FIRST)
    manager.delete_entry(bypass_dialog=True)
    assert manager.entry_path_from_name(FIRST).is_file() and FIRST in manager.entries
    assert len(told) == 1 and 'is loaded' in told[0]


def test_the_window_says_why_the_loaded_one_is_not_edited_there(bar, manager):
    load(manager, FIRST)
    assert 'is loaded in the Dashboard' in manager.mainwindow.statusBar().currentMessage()
    bar.selector.setCurrentText(SECOND)
    assert manager.mainwindow.statusBar().currentMessage() == ''
