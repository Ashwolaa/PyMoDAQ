"""The Instruments panel: its model (devices and legacy controllers, ticks, placement) and its tree, by device"""
from __future__ import annotations

import numpy as np
import pytest
from qtpy.QtCore import QObject, QPoint, Signal

from pymodaq_gui.utils.status_palette import Status

from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.managers.instruments import model as model_module
from pymodaq.utils.managers.instruments import panel as panel_module
from pymodaq.utils.managers.instruments.model import (
    TAKE_OVER_OWNER, Description, DeviceInstrument, InstrumentsModel, LegacyInstrument, Placement, Role,
    group_legacy_modules)
from pymodaq.utils.managers.instruments.panel import TAKE_OVER, InstrumentsPanel
from pymodaq.utils.managers.instruments.panel_items import INSTRUMENT_TYPE, SHOW_TOGGLE_TYPE, STATUS_LED_TYPE


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.array([1.0]) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Stage(Device):
    params: list = []
    enable = control(values=['disabled', 'enabled'], merge_into='x')
    x = control(units='mm', lo=0, hi=10, readback=True, label='X')
    power = measurement(units='W')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names):
        return _Reading(names)

    def write(self, name, value):
        pass


@pytest.fixture
def registry():
    registry = DeviceRegistry()
    yield registry
    registry.close_all()


@pytest.fixture
def stage(registry):
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=0), Stage)
    return DeviceInstrument(controller, 'stage')


class _Led(QObject):
    state_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.state = 'uninitialized'

    def get_state(self):
        return self.state

    def set_state(self, state):
        self.state = state
        self.state_changed.emit(state)


class _UI:
    def __init__(self):
        self.status_led = _Led()
        self.settings_shown = []

    def show_settings(self, show=True):
        self.settings_shown.append(show)


class FakeModule(QObject):
    """What LegacyInstrument uses of a DAQ_Move/DAQ_Viewer"""

    init_signal = Signal(bool)

    def __init__(self, title, master=True, id=0, actuator=True, calls=None):
        super().__init__()
        self.title, self.master, self.id, self.actuator = title, master, id, actuator
        self.ui = _UI()
        self.initialized_state = False
        self.calls = calls if calls is not None else []

    def init_hardware_ui(self, do_init=True):
        self.calls.append((self.title, do_init))

    def answer_init(self, done=True):
        self.initialized_state = done
        self.ui.status_led.set_state('idle' if done else 'uninitialized')
        self.init_signal.emit(done)


@pytest.fixture(autouse=True)
def fake_modules_have_a_role(monkeypatch):
    original = model_module._is_actuator
    monkeypatch.setattr(model_module, '_is_actuator',
                        lambda module: module.actuator if isinstance(module, FakeModule) else original(module))


# ── A device ─────────────────────────────────────────────────────────────────


def test_a_device_lists_its_quantities_with_keys_and_roles(stage):
    assert [(item.key, item.role, item.label) for item in stage.items] == [
        ('stage/power', Role.MEASUREMENT, 'Power'), ('stage/x_readback', Role.MEASUREMENT, 'X readback'),
        ('stage/enable', Role.CONTROL, 'Enable'), ('stage/x', Role.CONTROL, 'X')]
    # only a row is ticked: the readback and the merged control are shown in x's
    assert [item.name for item in stage.items if item.tickable] == ['power', 'x']
    assert stage.channels('x') == ['x', 'x_readback', 'enable']
    assert stage.row_heads == ['power', 'x']
    assert [stage.row_of(name) for name in ('power', 'x', 'x_readback', 'enable')] == ['power', 'x', 'x', 'x']
    assert stage.row_key('x_readback') == 'stage/x'


def test_a_device_status_follows_its_controller(stage, qtbot):
    controller = stage.controller
    assert stage.status == Status.OFF and {item.status for item in stage.items} == {Status.OFF}
    controller.thread.ini_hardware()
    assert stage.status == Status.IDLE and stage.initialized
    assert stage.item('stage/power').status == Status.IDLE

    controller.poll('power', 50)
    assert stage.item('stage/power').status == Status.RUNNING
    controller.stop_poll('power')
    assert stage.item('stage/power').status == Status.IDLE

    with controller.claim(['x'], 'Scan'):
        assert (stage.item('stage/x').status, stage.item('stage/x').owner) == (Status.RUNNING, 'Scan')
    assert (stage.item('stage/x').status, stage.item('stage/x').owner) == (Status.IDLE, None)

    controller.read_failed.emit('power', 'timeout')
    assert stage.item('stage/power').status == Status.ERROR
    controller.new_reading.emit('power', 1.0, 0.0)
    assert stage.item('stage/power').status == Status.IDLE

    controller.device_error.emit('bus error')
    assert stage.status == Status.ERROR


def test_a_device_opens_and_closes_through_its_thread(stage, qtbot):
    stage.initialize(True)
    qtbot.waitUntil(lambda: stage.initialized, timeout=2000)
    closing = []
    stage.controller.about_to_close.connect(lambda: closing.append(stage.controller.connected))
    stage.initialize(False)
    assert closing == [True]  # told while still open: the host stops what it acquires first
    qtbot.waitUntil(lambda: not stage.initialized, timeout=2000)


def test_an_opening_that_failed_shows_whoever_asked_for_it(stage, qtbot, monkeypatch):
    def unplugged(self, settings):
        raise ConnectionError('unplugged')

    monkeypatch.setattr(Stage, 'open', unplugged)
    stage.controller.open_device()  # not through the instrument: a bar's Ini., a script
    qtbot.waitUntil(lambda: stage.status == Status.ERROR, timeout=2000)

    monkeypatch.undo()
    stage.controller.open_device()
    qtbot.waitUntil(lambda: stage.status == Status.IDLE, timeout=2000)
    stage.controller.close_device()
    qtbot.waitUntil(lambda: stage.status == Status.OFF, timeout=2000)


def test_its_settings_are_the_hosts_to_show(stage):
    shown = []
    stage.show_settings(True)  # no host yet: nothing to call
    stage.settings_requested = shown.append
    stage.show_settings(False)
    assert shown == [False] and not stage.settings_shown


# ── The model ────────────────────────────────────────────────────────────────


def test_ticks_and_placements_of_a_device(stage):
    model = InstrumentsModel()
    ticks, placements = [], []
    model.in_use_changed.connect(lambda key, used: ticks.append((key, used)))
    model.placement_changed.connect(lambda key, placement: placements.append((key, placement)))
    model.add(stage, in_use={'x', 'x_readback'})

    assert model.in_use() == ['stage/x']  # x_readback is not a row: ignored
    with pytest.raises(ValueError, match="another one's row"):
        model.set_in_use('stage/x_readback', True)
    model.set_in_use('stage/power', True)
    model.set_in_use('stage/power', True)  # no change, no signal
    assert ticks == [('stage/power', True)]

    assert model.placements() == {'stage/power': 'common', 'stage/x': 'common'}
    model.set_device_placement(stage, Placement.DEVICE)
    assert placements == [('stage/power', 'device'), ('stage/x', 'device')]
    assert model.device_placement(stage) == Placement.DEVICE
    model.restore_placements({'stage/x': 'common', 'stage/gone': 'device', 'stage/power': 'nowhere'})
    assert model.placements() == {'stage/power': 'device', 'stage/x': 'common'}
    assert model.device_placement(stage) == Placement.COMMON  # not all of its rows in its own dock
    with pytest.raises(KeyError):
        model.set_placement('stage/x_readback', Placement.DEVICE)  # shown in x's row, never placed alone


def test_titles_are_unique(stage, registry):
    model = InstrumentsModel()
    model.add(stage)
    other = registry.attach(DeviceKey(hardware_class=Stage, controller_id=1), Stage)
    with pytest.raises(ValueError, match='already titled'):
        model.add(DeviceInstrument(other, 'stage'))


def test_removing_a_device_forgets_its_ticks(stage):
    model = InstrumentsModel()
    model.add(stage, in_use={'x'})
    model.remove(stage)
    assert model.instruments == [] and model.in_use() == [] and model.placements() == {}


# ── Legacy controllers ───────────────────────────────────────────────────────


def test_legacy_modules_are_grouped_by_controller():
    master = FakeModule('master', id=7)
    slave = FakeModule('slave', master=False, id=7, actuator=False)
    alone = FakeModule('alone', id=3)
    from_extension = FakeModule('pid', master=False, id=0)  # its master is the extension, not a module
    assert group_legacy_modules([slave, alone, master, from_extension]) == [[alone], [master, slave],
                                                                           [from_extension]]


def test_a_legacy_controller_opens_its_master_first():
    calls = []
    master = FakeModule('master', id=7, calls=calls)
    slave = FakeModule('slave', master=False, id=7, actuator=False, calls=calls)
    instrument = LegacyInstrument([master, slave])
    assert [(item.key, item.role, item.tickable) for item in instrument.items] == [
        ('master', Role.CONTROL, False), ('slave', Role.MEASUREMENT, False)]

    instrument.initialize(True)
    assert calls == [('master', True)]  # the slaves wait for its controller
    master.answer_init(True)
    assert calls == [('master', True), ('slave', True)]
    assert instrument.status == Status.IDLE

    calls.clear()
    instrument.initialize(False)
    assert calls == [('slave', False), ('master', False)]


def test_a_legacy_slave_is_not_opened_when_its_master_fails():
    calls = []
    master = FakeModule('master', id=7, calls=calls)
    instrument = LegacyInstrument([master, FakeModule('slave', master=False, id=7, calls=calls)])
    instrument.initialize(True)
    master.answer_init(False)
    assert calls == [('master', True)]
    assert instrument.status == Status.OFF


def test_a_legacy_status_follows_its_leds():
    master, slave = FakeModule('master', id=7), FakeModule('slave', master=False, id=7)
    instrument = LegacyInstrument([master, slave])
    master.ui.status_led.set_state('idle')
    slave.ui.status_led.set_state('busy')
    assert (instrument.item('slave').status, instrument.status) == (Status.RUNNING, Status.RUNNING)
    slave.ui.status_led.set_state('error')
    assert instrument.status == Status.ERROR
    instrument.show_settings(True)
    assert master.ui.settings_shown == [True]


def test_legacy_modules_cannot_be_ticked():
    model = InstrumentsModel()
    model.add(LegacyInstrument([FakeModule('move')]))
    with pytest.raises(ValueError, match='legacy module'):
        model.set_in_use('move', True)


def test_set_legacy_modules_regroups():
    model = InstrumentsModel()
    master, slave = FakeModule('master', id=7), FakeModule('slave', master=False, id=7)
    model.set_legacy_modules([master])
    first = model.legacy[0]
    model.set_legacy_modules([master])  # nothing changed: the same instrument stays
    assert model.legacy == [first]
    model.set_legacy_modules([master, slave])
    assert [instrument.modules for instrument in model.legacy] == [[master, slave]]
    model.set_legacy_modules([])
    assert model.instruments == []


def test_init_all_and_close_all(stage, qtbot):
    calls = []
    model = InstrumentsModel()
    model.add(stage)
    move = FakeModule('move', calls=calls)
    model.add(LegacyInstrument([move]))
    model.init_all()
    qtbot.waitUntil(lambda: stage.initialized, timeout=2000)
    assert calls == [('move', True)]
    move.answer_init(True)
    model.close_all()
    qtbot.waitUntil(lambda: not stage.initialized, timeout=2000)
    assert calls == [('move', True), ('move', False)]


# ── The panel ────────────────────────────────────────────────────────────────


@pytest.fixture
def panel(stage, qtbot):
    model = InstrumentsModel()
    model.add(stage, in_use={'x', 'power'})
    model.add(LegacyInstrument([FakeModule('move', id=7), FakeModule('cam', master=False, id=7, actuator=False)]))
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    yield panel
    panel.stop_following()  # before its widget goes


def tree(param):
    """{title: subtree} of what is shown, hidden parameters left out"""
    return {child.title(): tree(child) for child in param.children() if child.opts.get('visible', True)}


def test_by_device_an_instrument_is_a_collapsed_group(panel):
    assert tree(panel.settings) == {
        'stage': {'Details': {'Controller ID:': {}, 'Open at load:': {}}, 'Power': {'Name': {}},
                  'X': {'Name': {}, 'X readback': {}, 'Enable': {}}},  # one entry per toolbar: its name, what it shows
        'move': {'move': {}, 'cam': {}}}
    stage = panel.instrument_param(panel.model.instrument('stage'))
    assert not stage.opts['expanded'] and stage.type() == INSTRUMENT_TYPE
    assert stage.opts['status'] == Status.OFF and not stage.opts['initialized'] and not stage.opts['settings_shown']
    assert panel.item_param('stage/x').value() and panel.item_param('stage/x').type() == SHOW_TOGGLE_TYPE
    assert panel.item_param('cam').type() == STATUS_LED_TYPE  # a legacy module: its status, no tick


def test_a_tick_from_the_model_shows_in_the_tree(panel):
    panel.item_param('stage/power').setValue(False)
    assert not panel.model.is_in_use('stage/power')
    panel.model.set_in_use('stage/power', True)
    assert panel.item_param('stage/power').value()


def test_expanded_groups_stay_expanded_across_rebuilds(panel, registry):
    panel.instrument_param(panel.model.instrument('stage')).setOpts(expanded=True)
    other = registry.attach(DeviceKey(hardware_class=Stage, controller_id=5), Stage)
    panel.model.add(DeviceInstrument(other, 'stage2'))  # rebuilds the tree
    assert panel.instrument_param(panel.model.instrument('stage')).opts['expanded']
    assert not panel.instrument_param(panel.model.instrument('stage2')).opts['expanded']


def test_reveal_expands_and_selects_an_item(panel):
    panel.reveal('stage/power')
    assert panel.instrument_param(panel.model.instrument('stage')).opts['expanded']
    [item] = list(panel.item_param('stage/power').items)
    assert panel.tree.currentItem() is item


def test_a_row_is_named_on_its_name_line(panel, qtbot):
    told = []
    panel.tell = told.append
    line = panel.item_param('stage/x').child('row_name')
    assert line.value() == 'stage X'  # its default name
    line.setValue('Delay')
    assert panel.model.row_name('stage/x') == 'Delay'
    panel.item_param('stage/power').child('row_name').setValue('Delay')  # taken: refused
    assert panel.model.row_name('stage/power') == 'stage Power' and len(told) == 1
    qtbot.waitUntil(lambda: panel.item_param('stage/power').child('row_name').value() == 'stage Power')
    panel.item_param('stage/power').child('row_name').setValue('move')  # a legacy module's title
    assert panel.model.row_name('stage/power') == 'stage Power' and len(told) == 2
    line.setValue('')  # back to its default name
    assert panel.model.given_row_name('stage/x') == ''
    qtbot.waitUntil(lambda: line.value() == 'stage X')
    panel.model.set_row_name('stage/x', 'Sample X')  # from the model: the line follows
    assert line.value() == 'Sample X'
    assert panel.item_param('stage/x').title() == 'Sample X (X)'  # the row's line: its name, then its quantity
    panel.model.set_row_name('stage/x', '')
    assert panel.item_param('stage/x').title() == 'X'


def test_row_names_given_at_adding_are_unique(stage, registry, caplog):
    model = InstrumentsModel()
    model.add(stage, names={'x': 'Delay'})
    other = registry.attach(DeviceKey(hardware_class=Stage, controller_id=6), Stage)
    model.add(DeviceInstrument(other, 'stage2'), names={'x': 'Delay', 'power': 'Power'})
    assert model.row_name('stage2/x') == 'stage2 X' and model.row_name('stage2/power') == 'Power'
    model.remove(model.instrument('stage'))
    model.set_row_name('stage2/x', 'Delay')  # free again
    assert model.row_name('stage2/x') == 'Delay'


class GainStage(Stage):
    gain = control(lo=0, hi=5)  # a second control with a row of its own: one a row can switch to


@pytest.fixture
def gain_stage(registry):
    controller = registry.attach(DeviceKey(hardware_class=GainStage, controller_id=9), GainStage)
    return DeviceInstrument(controller, 'stage')


def test_switching_a_row_moves_its_name_tick_and_placement(gain_stage):
    stage = gain_stage
    model = InstrumentsModel()
    model.add(stage, in_use={'x'}, names={'x': 'Delay'})
    model.set_placement('stage/x', Placement.DEVICE)
    events = []
    model.row_switched.connect(lambda old, new: events.append(('switched', old, new)))
    model.in_use_changed.connect(lambda key, used: events.append(('in use', key, used)))
    model.switch_row('stage/x', 'stage/gain')
    assert events[:3] == [('switched', 'stage/x', 'stage/gain'), ('in use', 'stage/x', False),
                          ('in use', 'stage/gain', True)]  # moved first, then the usual write-backs
    assert model.row_name('stage/gain') == 'Delay' and model.given_row_name('stage/x') == ''
    assert model.placement('stage/gain') == Placement.DEVICE


def test_a_row_switches_only_to_a_free_quantity_of_its_device_and_role(gain_stage):
    stage = gain_stage
    model = InstrumentsModel()
    model.add(stage, in_use={'x', 'gain', 'power'})
    with pytest.raises(ValueError, match='already shown'):
        model.switch_row('stage/x', 'stage/gain')
    with pytest.raises(ValueError, match='role'):
        model.switch_row('stage/x', 'stage/power')


def test_a_legacy_module_s_details_are_edited_for_the_experiment(qtbot):
    details = {'cam': [{'title': 'Type:', 'type': 'str', 'value': 'Mock', 'readonly': True,
                        'detail_path': ('info', 'type')},
                       {'title': 'Controller ID:', 'type': 'int', 'value': 7, 'readonly': False,
                        'detail_path': ('controller', 'controller_ID')}]}
    model = InstrumentsModel()
    model.add(LegacyInstrument([FakeModule('cam', id=7, actuator=False)], details=details))
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    edits = []
    model.legacy_detail_changed.connect(lambda *edit: edits.append(edit))
    shown = panel.instrument_param(model.instrument('cam')).child('details')
    assert shown.child('detail0').opts['readonly'] and not shown.child('detail1').opts['readonly']
    shown.child('detail1').setValue(8)
    assert edits == [('cam', ('controller', 'controller_ID'), 8)]
    panel.stop_following()


def test_a_quantity_setting_has_a_default_until_set(stage):
    from pymodaq.utils.managers.instruments.model import quantity_setting_defaults
    default = quantity_setting_defaults()['wait_time']
    model = InstrumentsModel()
    model.add(stage, quantity_settings={'power': {'wait_time': default + 50, 'unknown': 1}})
    assert model.quantity_setting('stage/power', 'wait_time') == default + 50  # the unknown one dropped
    assert model.quantity_setting('stage/x', 'wait_time') == default
    changes = []
    model.quantity_setting_changed.connect(lambda *change: changes.append(change))
    model.set_quantity_setting('stage/x', 'wait_time', 10)
    model.set_quantity_setting('stage/x', 'wait_time', default)  # its default: no longer set
    assert changes == [('stage/x', 'wait_time', 10), ('stage/x', 'wait_time', None)]
    with pytest.raises(KeyError):
        model.set_quantity_setting('stage/x', 'software_average', 3)  # not a setting yet: no behaviour behind it


def test_the_search_filters_the_tree(panel):
    panel.search_settings_slot('readback')
    assert tree(panel.settings) == {'stage': {'X': {'X readback': {}}}}
    panel.search_settings_slot('')
    assert set(tree(panel.settings)) == {'stage', 'move'}


def header_of(group):
    """The title line shown for an instrument's group in the panel's tree"""
    [item] = group.items
    return item.treeWidget().itemWidget(item, 1)


def test_the_title_line_holds_ini_settings_and_the_status(panel, qtbot):
    stage = panel.model.instrument('stage')
    header = header_of(panel.instrument_param(stage))
    assert header.ini.icon().cacheKey() != header.settings.icon().cacheKey()
    assert not header.ini.isChecked() and header.led.get_state() == Status.OFF
    header.ini.trigger()  # a click
    qtbot.waitUntil(lambda: stage.initialized, timeout=2000)
    assert header.ini.isChecked() and header.led.get_state() == Status.IDLE
    header.ini.trigger()
    qtbot.waitUntil(lambda: not stage.initialized, timeout=2000)
    assert not header.ini.isChecked() and header.led.get_state() == Status.OFF


def test_ini_opens_and_shows_the_status(panel, qtbot):
    stage = panel.model.instrument('stage')
    group = panel.instrument_param(stage)
    group.request_ini(True)  # its button pressed
    qtbot.waitUntil(lambda: stage.initialized, timeout=2000)
    assert group.opts['status'] == Status.IDLE and group.opts['initialized']
    group.request_ini(False)
    qtbot.waitUntil(lambda: not stage.initialized, timeout=2000)
    assert group.opts['status'] == Status.OFF and not group.opts['initialized']


class Unplugged(Stage):
    """Opens only once plugged"""
    plugged = False

    def open(self, settings):
        if not Unplugged.plugged:
            raise ConnectionError('nothing on this port')


def test_the_ini_button_turns_on_only_once_the_device_is_open(registry, qtbot):
    Unplugged.plugged = False
    device = DeviceInstrument(registry.attach(DeviceKey(hardware_class=Unplugged, controller_id=0), Unplugged),
                              'unplugged')
    model = InstrumentsModel()
    model.add(device)
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    try:
        group = panel.instrument_param(device)
        ini = header_of(group).ini
        with qtbot.waitSignal(device.controller.device_status, timeout=2000):
            ini.trigger()  # a click: the device fails to open
        assert not ini.isChecked() and not group.opts['initialized']
        assert device.status == Status.ERROR and group.opts['status'] == Status.ERROR  # the failure shows

        Unplugged.plugged = True
        ini.trigger()
        qtbot.waitUntil(lambda: ini.isChecked(), timeout=2000)
        assert device.status == Status.IDLE
    finally:
        panel.stop_following()


def test_settings_follow_both_ways(panel):
    stage = panel.model.instrument('stage')
    shown = []
    stage.settings_requested = shown.append
    group = panel.instrument_param(stage)
    header_of(group).settings.trigger()  # a click
    assert shown == [True] and stage.settings_shown and group.opts['settings_shown']
    stage.show_settings(False)  # closed elsewhere: the button follows
    assert not group.opts['settings_shown'] and not header_of(group).settings.isChecked()


def test_a_row_is_shown_with_its_show_action(panel):
    param = panel.item_param('stage/power')
    [item] = param.items
    assert item.widget.action.isChecked()
    item.widget.action.trigger()  # a click
    assert not panel.model.is_in_use('stage/power') and not param.value()
    panel.model.set_in_use('stage/power', True)
    assert item.widget.action.isChecked()


def test_the_owner_is_in_the_title(panel):
    stage = panel.model.instrument('stage')
    stage.controller.thread.ini_hardware()
    with stage.controller.claim(['x'], 'Scan'):
        assert panel.item_param('stage/x').title() == 'X (driven by Scan)'
    assert panel.item_param('stage/x').title() == 'X'


def test_the_own_dock_button_places_all_the_rows_of_a_device(panel):
    stage = panel.model.instrument('stage')
    group = panel.instrument_param(stage)
    own_dock = header_of(group).own_dock
    assert not own_dock.isChecked() and not group.opts['own_dock']
    own_dock.trigger()  # a click
    assert panel.model.placements() == {'stage/power': 'device', 'stage/x': 'device'}
    assert own_dock.isChecked() and group.opts['own_dock']
    panel.model.set_placement('stage/x', Placement.COMMON)  # one row back with its role (an old layout file)
    assert not own_dock.isChecked()  # not all in its own dock
    own_dock.trigger()
    assert set(panel.model.placements().values()) == {'device'}
    own_dock.trigger()
    assert set(panel.model.placements().values()) == {'common'}


def test_a_legacy_instrument_has_no_own_dock_button(panel):
    group = panel.instrument_param(panel.model.instrument('move'))
    assert not header_of(group).own_dock_button.isVisibleTo(header_of(group))


def test_a_row_menu_only_takes_over(panel):
    assert panel.item_param('stage/x').opts['context'] == {}


def test_removing_an_instrument_removes_its_group(panel):
    panel.model.remove(panel.model.instrument('stage'))
    assert set(tree(panel.settings)) == {'move'}


def takeovers(row):
    """{entry: text} of the Take over entries of a row's context menu"""
    return {key: text for key, text in row.opts['context'].items() if key.startswith(TAKE_OVER)}


def test_each_launched_quantity_can_be_taken_over_once_confirmed(panel):
    stage = panel.model.instrument('stage')
    stage.controller.thread.ini_hardware()
    row = panel.item_param('stage/x')
    assert takeovers(row) == {}
    lost, asked = [], []
    stage.controller.ownership_lost.connect(lambda names, previous, owner: lost.append((names, previous, owner)))
    stage.controller.claim(['x', 'enable'], 'Scan')  # the row's control and the one merged into it
    assert takeovers(row) == {'take_over:x': 'Take over X from Scan', 'take_over:enable': 'Take over Enable from Scan'}

    panel.confirm_take_over = lambda label, role, owner: asked.append((label, role, owner)) or False
    row.contextMenu('take_over:x')  # declined
    assert asked == [('X', Role.CONTROL, 'Scan')] and stage.controller.owner_of('x') == 'Scan' and not lost

    panel.confirm_take_over = lambda label, role, owner: True
    row.contextMenu('take_over:x')
    assert lost == [(['x'], 'Scan', TAKE_OVER_OWNER)]
    assert stage.controller.owner_of('x') is None  # free for the row's toolbar
    assert stage.controller.owner_of('enable') == 'Scan'  # only what was taken over
    assert row.title() == 'X' and takeovers(row) == {'take_over:enable': 'Take over Enable from Scan'}


def test_a_measurement_is_taken_over_for_its_acquisition_only(panel):
    stage = panel.model.instrument('stage')
    stage.controller.thread.ini_hardware()
    with stage.controller.claim(['x_readback'], 'Scan'):  # its control stays free
        assert takeovers(panel.item_param('stage/x')) == {
            'take_over:x_readback': "Take over X readback's acquisition from Scan"}
        assert stage.controller.owner_of('x') is None
    assert takeovers(panel.item_param('stage/x')) == {}


def test_a_device_is_removed_from_its_title_line_once_confirmed(panel):
    stage = panel.model.instrument('stage')
    header = header_of(panel.instrument_param(stage))
    assert not header.remove_button.isHidden()
    assert not header_of(panel.instrument_param(panel.model.instrument('move'))).remove_button.isHidden()  # legacy too
    requested, asked = [], []
    panel.model.remove_requested.connect(requested.append)

    panel.confirm_remove = lambda title, along: asked.append((title, along)) or False
    header.remove.trigger()  # declined
    assert asked == [('stage', [])] and requested == []

    panel.confirm_remove = lambda title, along: True
    header.remove.trigger()
    assert requested == [stage]  # the host removes it: its modules and hardware are its own


def test_a_device_something_launches_is_not_removed(panel):
    stage = panel.model.instrument('stage')
    stage.controller.thread.ini_hardware()
    requested, told = [], []
    panel.model.remove_requested.connect(requested.append)
    panel.confirm_remove = lambda title, along: pytest.fail('nothing to confirm')
    panel.tell = told.append

    with stage.controller.claim(['x'], 'Scan'):
        header_of(panel.instrument_param(stage)).remove.trigger()
    assert requested == []
    assert told == ['stage is not removed: Scan launches X. Stop it, or take X over, first.']


# ── Details: what the experiment says of a device ────────────────────────────


class Serial(Stage):
    params = [{'title': 'Port:', 'name': 'port', 'type': 'list', 'limits': ['COM1', 'COM2'], 'value': 'COM1',
               'connection': True},
              {'title': 'Gain:', 'name': 'gain', 'type': 'int', 'value': 1}]


@pytest.fixture
def serial_panel(registry, qtbot):
    controller = registry.attach(DeviceKey(hardware_class=Serial, controller_id=4), Serial)
    model = InstrumentsModel()
    model.add(DeviceInstrument(controller, 'serial', controller_id=4, open_at_load=False))
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    yield panel
    panel.stop_following()


def details_of(panel, title):
    return panel.instrument_param(panel.model.instrument(title)).child('details')


def test_the_details_of_a_device(serial_panel):
    details = details_of(serial_panel, 'serial')
    assert not details.opts['expanded']
    assert [child.title() for child in details.children()] == ['Controller ID:', 'Open at load:', 'Port:']
    assert details['controller_id'] == 4 and details.child('controller_id').opts['readonly']
    assert not details['open_at_load']
    port = details.child('connection__port')
    assert port.value() == 'COM1' and port.opts['limits'] == ['COM1', 'COM2'] and not port.opts['readonly']


def test_a_connection_setting_edited_in_the_details_is_the_device_s(serial_panel):
    serial = serial_panel.model.instrument('serial')
    port = details_of(serial_panel, 'serial').child('connection__port')
    port.setValue('COM2')
    assert serial.controller.settings['port'] == 'COM2'
    serial.controller.settings.child('port').setValue('COM1')  # changed elsewhere: the details follow
    assert port.value() == 'COM1'


def test_the_connection_settings_are_read_only_while_the_device_is_open(serial_panel, qtbot):
    serial = serial_panel.model.instrument('serial')
    port = details_of(serial_panel, 'serial').child('connection__port')
    serial.initialize(True)
    qtbot.waitUntil(lambda: port.opts['readonly'], timeout=2000)
    serial.initialize(False)
    qtbot.waitUntil(lambda: not port.opts['readonly'], timeout=2000)


def test_open_at_load_is_asked_to_the_model(serial_panel):
    serial = serial_panel.model.instrument('serial')
    changes = []
    serial_panel.model.open_at_load_changed.connect(lambda title, value: changes.append((title, value)))
    details_of(serial_panel, 'serial').child('open_at_load').setValue(True)
    assert serial.open_at_load and changes == [('serial', True)]


def test_a_legacy_instrument_without_an_experiment_entry_has_no_details(panel):
    assert 'details' not in [child.name() for child in panel.instrument_param(panel.model.instrument('move'))]


def detail(title, value, path, readonly=False):
    """A Detail as the experiment gives it (see legacy_detail_params)"""
    return {'title': title, 'type': 'bool' if isinstance(value, bool) else 'str', 'value': value,
            'readonly': readonly, 'detail_path': path}


def test_a_legacy_instrument_shows_its_details_as_its_entries_hold_them(qtbot):
    move, slave = FakeModule('move', id=7), FakeModule('cam', master=False, id=7, actuator=False)
    details = {'move': [detail('Type:', 'Mock', ('info', 'type'), readonly=True),
                        detail('Init?:', True, ('info', 'init'))],
               'cam': [detail('Type:', 'MockCam', ('info', 'type'), readonly=True)]}
    model = InstrumentsModel()
    model.set_legacy_modules([move, slave], details_of=lambda module: details.get(module.title, []))
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    try:
        group = details_of(panel, 'move')
        assert tree(group) == {'move': {'Type:': {}, 'Init?:': {}}, 'cam': {'Type:': {}}}
        assert group['move', 'detail0'] == 'Mock' and group['move', 'detail1'] is True
        assert group.child('move', 'detail0').opts['readonly'] and not group.child('move', 'detail1').opts['readonly']
    finally:
        panel.stop_following()


def test_the_details_follow_the_experiment_for_modules_kept(qtbot):
    move = FakeModule('move', id=7)
    said = {'move': [detail('Init?:', True, ('info', 'init'))]}
    model = InstrumentsModel()
    model.set_legacy_modules([move], details_of=lambda module: said[module.title])
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    try:
        said['move'] = [detail('Init?:', False, ('info', 'init'))]  # another experiment loaded, the same module kept
        model.set_legacy_modules([move], details_of=lambda module: said[module.title])
        assert details_of(panel, 'move')['detail0'] is False
    finally:
        panel.stop_following()


# ── Adding, from the panel ───────────────────────────────────────────────────


def texts(menu):
    return [action.text() for action in menu.actions() if not action.isSeparator()]


def test_add_is_on_the_open_all_close_all_row(panel):
    assert [action.text() for action in panel.toolbar.actions()] == ['Open all', 'Close all', 'Add…']
    asked = []
    panel.on_add = asked.append
    panel.add_action.trigger()
    assert asked == [None]


def test_a_right_click_on_empty_space_adds(panel):
    asked = []
    panel.on_add = asked.append
    menu = panel.menu_for(None)
    assert texts(menu) == ['Add…']
    menu.actions()[0].trigger()
    assert asked == [None]


def test_a_right_click_on_a_legacy_master_adds_its_slave_opens_and_removes(panel):
    move = panel.model.instrument('move')
    asked, confirmed, requested = [], [], []
    panel.on_add = asked.append
    panel.confirm_remove = lambda title, along: confirmed.append((title, along)) or True
    panel.model.remove_requested.connect(requested.append)
    menu = panel.menu_for(panel.instrument_param(move))
    assert texts(menu) == ['Add…', 'Add Slave of move…', 'Open', 'Remove']
    next(action for action in menu.actions() if action.text() == 'Add Slave of move…').trigger()
    assert asked == ['move']
    next(action for action in menu.actions() if action.text() == 'Remove').trigger()
    assert confirmed == [('move', ['cam'])]  # its Slave goes with it: named in the one question
    assert requested == [move]  # through the model, as a device


def test_a_right_click_on_a_device_opens_closes_and_removes_it_but_adds_no_slave(panel, qtbot):
    stage = panel.model.instrument('stage')
    menu = panel.menu_for(panel.instrument_param(stage))
    assert texts(menu) == ['Add…', 'Open', 'Remove']
    next(action for action in menu.actions() if action.text() == 'Open').trigger()
    qtbot.waitUntil(lambda: stage.initialized, timeout=2000)
    assert texts(panel.menu_for(panel.instrument_param(stage))) == ['Add…', 'Close', 'Remove']
    requested = []
    panel.model.remove_requested.connect(requested.append)
    panel.confirm_remove = lambda title, along: True
    next(action for action in panel.menu_for(panel.instrument_param(stage)).actions()
         if action.text() == 'Remove').trigger()
    assert requested == [stage]


def test_the_right_click_menu_is_the_tree_s_on_empty_space_and_title_lines_only(panel):
    tree = panel.tree
    panel.settings_tree.resize(400, 600)
    panel.settings_tree.show()
    viewport = tree.viewport()
    assert texts(panel.menu_at(QPoint(5, viewport.height() - 3))) == ['Add…']  # below the last line
    [item] = panel.instrument_param(panel.model.instrument('stage')).items
    assert texts(panel.menu_at(tree.visualItemRect(item).center()))[0] == 'Add…'
    item.setExpanded(True)
    row = panel.item_param('stage/x')
    [row_item] = row.items
    assert panel.menu_at(tree.visualItemRect(row_item).center()) is None  # a row keeps its own menu


# ── What each quantity is, and the parts of a row ────────────────────────────

@pytest.fixture
def columns_kept_in_memory(monkeypatch):
    """The columns chosen are not written in the preferences"""
    saved = []
    monkeypatch.setattr(type(panel_module.config), 'save', lambda self: saved.append(True))
    before = panel_module.config.get(panel_module.HIDDEN_COLUMNS, [])
    yield saved
    panel_module.config[panel_module.HIDDEN_COLUMNS] = before


def line_of(panel, key):
    [line] = [line for line in panel.item_param(key).items if line.treeWidget() is panel.tree]
    return [line.text(column) for column in panel_module.COLUMNS.values()]


class Described(Device):
    params: list = []
    spectrum = measurement(units='counts', shape=(256,), docs='Counts by pixel')
    image = measurement(shape=(32, 64))
    trace = measurement(shape=(None,))
    state = measurement(values=['idle', 'running'])
    gain = control(lo=1)
    mode = control(values=[f'mode number {number}' for number in range(10)])

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names):
        return _Reading(names)

    def write(self, name, value):
        pass


def test_a_device_describes_its_quantities(registry, stage):
    assert [stage.describe(name) for name in ('x', 'x_readback', 'enable', 'power')] == [
        Description('control', '0 to 10', 'mm'), Description('readback', '', 'mm'),
        Description('control', 'disabled, enabled', ''), Description('measurement', '', 'W')]
    controller = registry.attach(DeviceKey(hardware_class=Described, controller_id=0), Described)
    device = DeviceInstrument(controller, 'described')
    assert {name: device.describe(name).values for name in ('spectrum', 'image', 'trace', 'state', 'gain')} == {
        'spectrum': '1D, 256 points', 'image': '2D, 32 × 64', 'trace': '1D', 'state': 'idle, running',
        'gain': 'from 1'}
    assert device.describe('spectrum').docs == 'Counts by pixel'


def test_the_panel_says_what_each_line_is(qtbot, registry, stage, columns_kept_in_memory):
    model = InstrumentsModel()
    model.add(stage, in_use={'x'})
    model.add(DeviceInstrument(registry.attach(DeviceKey(hardware_class=Described, controller_id=0), Described), 'd'))
    model.add(LegacyInstrument([FakeModule('move', id=7), FakeModule('cam', master=False, id=7, actuator=False)]))
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    assert line_of(panel, 'stage/x') == ['control', '0 to 10', 'mm']
    assert line_of(panel, 'stage/x_readback') == ['readback', '', 'mm']
    assert line_of(panel, 'move')[0] == 'actuator' and line_of(panel, 'cam')[0] == 'detector'
    [line] = panel.item_param('d/mode').items
    column = panel_module.COLUMNS['Values']
    assert line.text(column).endswith('…') and 'mode number 9' in line.toolTip(column)
    panel.stop_following()


def test_a_legacy_module_s_line_shows_its_status(qtbot):
    move = FakeModule('move')
    model = InstrumentsModel()
    model.add(LegacyInstrument([move]))
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    [line] = panel.item_param('move').items
    for state, status in (('idle', Status.IDLE), ('busy', Status.RUNNING), ('error', Status.ERROR),
                          ('uninitialized', Status.OFF)):
        move.ui.status_led.set_state(state)
        assert line.widget.get_state() == status
        assert line.widget.isEnabled()  # painted grey otherwise, whatever its state
    panel.stop_following()


def test_a_column_hidden_stays_so_the_next_time(qtbot, stage, columns_kept_in_memory):
    model = InstrumentsModel()
    model.add(stage)
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    actions = {action.text(): action for action in panel.columns_menu().actions()}
    assert list(actions) == ['Type', 'Values', 'Unit'] and all(action.isChecked() for action in actions.values())
    actions['Values'].setChecked(False)
    assert panel.tree.isColumnHidden(panel_module.COLUMNS['Values']) and columns_kept_in_memory

    another = InstrumentsPanel(model)
    qtbot.addWidget(another.widget)
    assert [another.tree.isColumnHidden(column) for column in panel_module.COLUMNS.values()] == [False, True, False]
    for shown in (panel, another):
        shown.stop_following()


def test_a_part_of_a_row_is_shown_or_hidden_from_its_line(qtbot, stage):
    model = InstrumentsModel()
    model.add(stage, in_use={'x'}, hidden_parts={'enable', 'power', 'unknown'})
    assert not model.is_part_shown('stage/enable') and model.is_part_shown('stage/x_readback')
    assert model.is_part_shown('stage/power')  # a row of its own: ignored
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    changes = []
    model.part_shown_changed.connect(lambda *change: changes.append(change))
    assert panel.item_param('stage/enable').value() is False
    panel.item_param('stage/enable').setValue(True)
    panel.item_param('stage/x_readback').setValue(False)
    assert changes == [('stage/enable', True), ('stage/x_readback', False)]
    model.set_part_shown('stage/x_readback', True)
    assert panel.item_param('stage/x_readback').value() is True
    assert model.is_in_use('stage/x')  # its row is not concerned
    with pytest.raises(ValueError, match='not a part'):
        model.set_part_shown('stage/x', False)
    panel.stop_following()
