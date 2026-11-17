"""The Instruments panel: its model (devices and legacy controllers, ticks, placement) and its two views"""
from __future__ import annotations

import numpy as np
import pytest
from qtpy.QtCore import QObject, Qt, Signal

from pymodaq_gui.utils.status_palette import Status

from pymodaq.control_modules.hardware.capabilities import control, measurement
from pymodaq.control_modules.hardware.hardware_registry import HardwareKey, HardwareRegistry
from pymodaq.utils.managers.instruments import model as model_module
from pymodaq.utils.managers.instruments.model import (
    DeviceInstrument, InstrumentsModel, LegacyInstrument, Placement, Role, group_legacy_modules)
from pymodaq.utils.managers.instruments.panel import NAME, InstrumentsPanel, ViewMode


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.array([1.0]) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Stage:
    params: list = []
    enable = control(values=['disabled', 'enabled'], merge_into='x')
    x = control(units='mm', lo=0, hi=10, readback=True, label='X')
    power = measurement(units='W')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        return _Reading(names)

    def write(self, name, value):
        pass


@pytest.fixture
def registry():
    registry = HardwareRegistry()
    yield registry
    registry.close_all()


@pytest.fixture
def stage(registry):
    controller = registry.attach(HardwareKey(hardware_class=Stage, controller_id=0), Stage)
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
        ('stage/power', Role.MEASUREMENT, 'power'), ('stage/x_readback', Role.MEASUREMENT, 'X readback'),
        ('stage/enable', Role.CONTROL, 'enable'), ('stage/x', Role.CONTROL, 'X')]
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
    stage.about_to_close.connect(lambda: closing.append(stage.controller.connected))
    stage.initialize(False)
    assert closing == [True]  # told while still open: the host stops what it acquires first
    qtbot.waitUntil(lambda: not stage.initialized, timeout=2000)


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
    model.restore_placements({'stage/x': 'common', 'stage/gone': 'device', 'stage/power': 'nowhere'})
    assert model.placements() == {'stage/power': 'device', 'stage/x': 'common'}
    with pytest.raises(KeyError):
        model.set_placement('stage/x_readback', Placement.DEVICE)  # shown in x's row, never placed alone


def test_titles_are_unique(stage, registry):
    model = InstrumentsModel()
    model.add(stage)
    other = registry.attach(HardwareKey(hardware_class=Stage, controller_id=1), Stage)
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
    model.add(stage, in_use={'x', 'x_readback', 'power'})
    model.add(LegacyInstrument([FakeModule('move', id=7), FakeModule('cam', master=False, id=7, actuator=False)]))
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel)
    return panel


def texts(view):
    """{top level: [children]} as shown, hidden ones left out"""
    shown = {}
    for index in range(view.topLevelItemCount()):
        top = view.topLevelItem(index)
        if not top.isHidden():
            shown[top.text(NAME)] = [top.child(i).text(NAME) for i in range(top.childCount())
                                     if not top.child(i).isHidden()]
    return shown


def children(tree_item):
    return [tree_item.child(i).text(NAME) for i in range(tree_item.childCount()) if not tree_item.child(i).isHidden()]


def test_two_views_of_one_model(panel):
    # one entry per toolbar: x's readback and merged control are shown under x, as in its toolbar
    assert texts(panel.by_device) == {'stage': ['power', 'X'], 'move': ['move', 'cam']}
    assert texts(panel.by_role) == {'Controls': ['stage/X', 'move'], 'Measurements': ['stage/power', 'cam']}
    for view in (panel.by_device, panel.by_role):
        assert children(view.items['stage/x']) == ['X readback', 'enable']
    assert panel.view_mode == ViewMode.BY_DEVICE
    panel.by_role_action.trigger()
    assert panel.view_mode == ViewMode.BY_ROLE


def test_a_tick_in_one_view_is_a_tick_in_the_other(panel):
    by_device = panel.by_device.items['stage/power']
    by_role = panel.by_role.items['stage/power']
    by_device.setCheckState(NAME, Qt.CheckState.Unchecked)
    assert not panel.model.is_in_use('stage/power')
    assert by_role.checkState(NAME) == Qt.CheckState.Unchecked
    panel.model.set_in_use('stage/power', True)
    assert by_device.checkState(NAME) == by_role.checkState(NAME) == Qt.CheckState.Checked
    for key in ('move', 'stage/x_readback', 'stage/enable'):  # a legacy module, quantities shown in x's row
        assert not panel.by_device.items[key].flags() & Qt.ItemFlag.ItemIsUserCheckable


def test_the_filter_applies_to_both_views(panel):
    panel.set_filter('readback')  # shown with the row it is in
    assert texts(panel.by_device) == {'stage': ['X']}
    assert children(panel.by_device.items['stage/x']) == ['X readback']
    assert texts(panel.by_role) == {'Controls': ['stage/X'], 'Measurements': []}
    panel.set_filter('stage')  # an instrument matching shows all it holds
    assert texts(panel.by_device) == {'stage': ['power', 'X']}
    assert children(panel.by_device.items['stage/x']) == ['X readback', 'enable']
    panel.set_filter('')
    assert set(texts(panel.by_device)) == {'stage', 'move'}


def test_ini_and_settings_buttons(panel, qtbot):
    stage = panel.model.instrument('stage')
    shown = []
    stage.settings_requested = shown.append
    panel.settings_button(stage).click()
    assert shown == [True]
    panel.ini_button(stage).click()
    qtbot.waitUntil(lambda: stage.initialized, timeout=2000)
    assert panel.ini_button(stage).isChecked()
    stage.initialize(False)  # closed from elsewhere: the button follows
    qtbot.waitUntil(lambda: not panel.ini_button(stage).isChecked(), timeout=2000)


def test_status_and_owner_columns_follow_the_model(panel):
    stage = panel.model.instrument('stage')
    stage.controller.thread.ini_hardware()
    with stage.controller.claim(['x'], 'Scan'):
        assert panel.by_device.items['stage/x'].text(4) == 'Scan'
        assert panel.by_role.items['stage/x'].text(4) == 'Scan'
    assert panel.by_device.items['stage/x'].text(4) == ''


def test_placement_from_the_context_menu(panel):
    device_row = panel.by_device.instrument_items[panel.model.instrument('stage')]
    common, device = panel.placement_actions(device_row)
    device.trigger()
    assert panel.model.placements() == {'stage/power': 'device', 'stage/x': 'device'}
    readback = panel.by_device.items['stage/x_readback']  # placed with its row, x
    common, device = panel.placement_actions(readback)
    assert device.isChecked()
    common.trigger()
    assert panel.model.placement('stage/x') == Placement.COMMON
    legacy_row = panel.by_device.instrument_items[panel.model.instrument('move')]
    assert panel.placement_actions(legacy_row) == []


def test_removing_an_instrument_removes_its_rows(panel):
    panel.model.remove(panel.model.instrument('stage'))
    assert texts(panel.by_device) == {'move': ['move', 'cam']}
    assert texts(panel.by_role) == {'Controls': ['move'], 'Measurements': ['cam']}
