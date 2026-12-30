"""DeviceHost: what a tick and a placement put in the Dashboard (rows, viewers, the device's own dock)"""
from __future__ import annotations

import gc
import json
import weakref

import numpy as np
import pytest
from qtpy import QtWidgets

from pymodaq_gui.utils import DockArea
from pymodaq_gui.utils.widgets.toolbar_columns import line_up

from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.managers.experiment.devices import DeviceInfo
from pymodaq.utils.managers.instruments.host import DeviceHost
from pymodaq.utils.managers.instruments.model import (
    DeviceInstrument, InstrumentsModel, Placement, Role, group_legacy_modules)


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.array([1.0]) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Stage(Device):
    params = [{'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
              {'title': 'Speed:', 'name': 'speed', 'type': 'float', 'value': 10.0}]
    enable = control(values=['disabled', 'enabled'], merge_into='x')
    x = control(units='mm', lo=0, hi=10, readback=True, label='X')
    gain = control(lo=0, hi=5, ui_add=('show_graph',))  # no readback: Show Graph plots its own value
    power = measurement(units='W')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names):
        return _Reading(names)

    def write(self, name, value):
        pass


class FakeCommonDocks:
    """Records what goes to the common docks"""

    def __init__(self):
        self.rows: dict[Role, list] = {Role.CONTROL: [], Role.MEASUREMENT: []}
        self.viewers: dict[str, tuple[str, QtWidgets.QWidget]] = {}

    def add_row(self, role, row):
        self.rows[role].append(row.toolbar)

    def remove_row(self, role, row):
        self.rows[role].remove(row.toolbar)

    def update_alignment(self, role):
        pass

    def replace_row(self, role, old, new):
        rows = self.rows[role]
        rows[rows.index(old.toolbar)] = new.toolbar

    def add_viewer(self, name, title, widget):
        self.viewers[name] = (title, widget)

    def remove_viewer(self, name):
        del self.viewers[name]


@pytest.fixture
def registry():
    registry = DeviceRegistry()
    yield registry
    registry.close_all()


@pytest.fixture
def host(registry, qtbot):
    area = DockArea()
    qtbot.addWidget(area)
    model = InstrumentsModel()
    common = FakeCommonDocks()
    host = DeviceHost(model, common, area)
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=0), Stage)
    controller.thread.ini_hardware()
    model.add(DeviceInstrument(controller, 'stage'), in_use={'x', 'power'})
    yield host, model, common, area
    for instrument in list(model.instruments):
        model.remove(instrument)


def row_names(common, role):
    """The rows in the common docks"""
    return [toolbar.windowTitle() for toolbar in common.rows[role]]


def show_graph(host, head, channel):
    host.device('stage').rows[head].get_action(f'{channel}_show_graph').trigger()


def test_a_tick_shows_a_row_with_its_role(host):
    host, model, common, area = host
    device = host.device('stage')
    assert set(device.rows) == {'x', 'power'}  # gain is unticked
    assert row_names(common, Role.CONTROL) == ['x'] and row_names(common, Role.MEASUREMENT) == ['power']
    assert device.open_viewers == {} and common.viewers == {}  # graphs are opened by Show Graph only
    assert device.dock is None
    model.set_in_use('stage/gain', True)
    assert row_names(common, Role.CONTROL) == ['x', 'gain']
    model.set_in_use('stage/x', False)
    assert set(device.rows) == {'power', 'gain'} and row_names(common, Role.CONTROL) == ['gain']


def test_a_common_row_is_a_row_of_its_own_named_after_its_device(host, qtbot):
    host, model, common, area = host
    device = host.device('stage')
    assert common.rows[Role.CONTROL] == [device.rows['x'].toolbar]  # no device header in the common docks
    caption = device.rows['x'].get_action('x_name').widget
    assert caption.text() == 'stage X'  # its default name: its device's title, then its quantity's label
    assert caption.width() > 0  # the name is not squeezed out


def test_a_common_row_is_named_as_a_module_and_lines_up_its_columns_across_devices(host, registry):
    host, model, common, area = host
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=1), Stage)
    model.add(DeviceInstrument(controller, 'other'), in_use={'gain'})
    x, gain = host.device('stage').rows['x'], host.device('other').rows['gain']
    assert x.caption_label.font().italic()  # the legacy modules' name font: the dock lines the names up
    assert set(x.alignment) == set(gain.alignment)  # the same columns, blank in one or the other
    model.set_placement('stage/x', Placement.DEVICE)
    assert not x.caption_label.font().italic()  # among its device's rows: the compact name again


def test_a_renamed_row_shows_its_new_name(host):
    host, model, common, area = host
    row = host.device('stage').rows['x']
    model.set_row_name('stage/x', 'Delay')
    assert row.caption_label.text() == 'Delay'
    model.set_placement('stage/x', Placement.DEVICE)  # its name goes with it
    assert row.caption_label.text() == 'Delay'
    model.set_row_name('stage/x', '')
    assert row.caption_label.text() == 'stage X'


def test_the_source_arrow_switches_the_row_in_place(host):
    host, model, common, area = host
    model.set_in_use('stage/gain', True)
    model.set_in_use('stage/x', False)
    model.set_in_use('stage/x', True)  # now gain, then x
    model.set_row_name('stage/gain', 'Delay')
    device = host.device('stage')
    menu = device.rows['gain'].source_button.menu()
    menu.aboutToShow.emit()
    entries = {action.text(): action for action in menu.actions() if not action.isSeparator()}
    assert list(entries)[2:] == ['Close stage' if device.instrument.initialized else 'Open stage', 'Remove this row']
    assert set(list(entries)[:2]) == {'X   (used by stage X)', 'Gain'}  # same role only; a used one names its row
    assert entries['Gain'].isChecked() and not entries['X   (used by stage X)'].isEnabled()
    model.set_in_use('stage/x', False)
    menu.aboutToShow.emit()
    [x] = [action for action in menu.actions() if action.text() == 'X']
    x.trigger()
    assert set(device.rows) == {'x', 'power'} and common.rows[Role.CONTROL] == [device.rows['x'].toolbar]
    assert device.rows['x'].caption_label.text() == 'Delay'  # the row kept its name


def test_the_source_menu_removes_the_row_and_closes_its_device(host, qtbot):
    host, model, common, area = host
    device = host.device('stage')
    qtbot.waitUntil(lambda: device.instrument.initialized, timeout=3000)
    menu = device.rows['x'].source_button.menu()

    def pick(text):
        menu.aboutToShow.emit()
        next(action for action in menu.actions() if action.text() == text).trigger()

    pick('Close stage')
    qtbot.waitUntil(lambda: not device.instrument.initialized, timeout=3000)
    pick('Remove this row')
    assert 'x' not in device.rows and not model.is_in_use('stage/x')


def test_a_part_of_a_row_is_hidden_from_its_toolbar(host, registry, qtbot):
    host, model, common, area = host
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=1), Stage)
    model.add(DeviceInstrument(controller, 'other'), in_use={'x'}, hidden_parts={'enable'})
    row, other = host.device('stage').rows['x'], host.device('other').rows['x']

    def shown(row, *names):
        return [row.get_action(name).action.isVisible() if hasattr(row.get_action(name), 'action')
                else row.get_action(name).isVisible() for name in names]
    readback = ('x_display', 'x_readback_read', 'x_readback_grab')
    assert shown(other, 'enable_merged') == [False] and shown(row, 'enable_merged') == [True]  # as it was added

    row.get_action('x_readback_grab').trigger()
    show_graph(host, 'x', 'x_readback')
    assert row.controller.is_polled('x_readback') and 'stage/x_readback' in common.viewers
    model.set_part_shown('stage/x_readback', False)
    assert shown(row, *readback) == [False] * 3
    assert 'stage/x_readback' not in common.viewers and not row.grabbing  # nothing goes on out of sight
    assert row.collective_action('grab') is None  # nor from the dock's button for all its rows
    assert shown(row, 'x_display_slot') == [True]  # blank: the other row has a display there
    blanks = [row.get_action(f'x_{column}_slot').widget for column in ('acquire', 'graph')]
    assert shown(row, 'x_acquire_slot', 'x_graph_slot') == [True] * 2  # so what comes after stays lined up
    assert [row.alignment[column] for column in ('acquire', 'graph')] == blanks
    model.set_part_shown('other/x_readback', False)
    assert shown(row, 'x_display_slot') == [True]  # a DAQ_Move of the dock may have one

    model.set_part_shown('stage/x_readback', True)
    assert shown(row, *readback) == [True] * 3 and shown(row, 'x_display_slot') == [False]
    assert shown(row, 'x_acquire_slot', 'x_graph_slot') == [False] * 2
    assert row.alignment['acquire'] is row.acquisition_button
    model.set_part_shown('stage/enable', False)
    model.set_in_use('stage/x', False)
    model.set_in_use('stage/x', True)  # another row
    assert shown(host.device('stage').rows['x'], 'enable_merged') == [False]


def test_grab_all_follows_a_row_whose_readback_is_hidden_then_shown(registry, qtbot):
    area, model, common = DockArea(), InstrumentsModel(), FakeCommonDocks()
    qtbot.addWidget(area)
    host = DeviceHost(model, common, area)
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=3), Stage)
    controller.thread.ini_hardware()
    stage = DeviceInstrument(controller, 'stage')
    model.add(stage, in_use={'x', 'power'}, hidden_parts={'x_readback'})
    model.set_device_placement(stage, Placement.DEVICE)
    device = host.device('stage')
    grab_all, grab = device.rows_block.bar.get_action('grab_all'), device.rows['x'].get_action('x_readback_grab')
    model.set_part_shown('stage/x_readback', True)
    grab.trigger()
    assert grab_all.isChecked()
    model.set_part_shown('stage/x_readback', False)
    assert not grab.isChecked() and not grab_all.isChecked()
    model.set_in_use('stage/x', False)
    assert 'x' not in device.rows
    model.remove(stage)


def test_a_move_settles_on_a_readback_that_is_hidden(host, qtbot):
    host, model, common, area = host
    model.set_part_shown('stage/x_readback', False)
    controller = host.device('stage').instrument.controller
    with qtbot.waitSignal(controller.settled, timeout=5000):
        controller.write('x', 1.0)


def test_a_switched_row_keeps_its_place_among_others(host, registry):
    host, model, common, area = host
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=2), Stage)
    model.add(DeviceInstrument(controller, 'other'), in_use={'x'})
    before = list(common.rows[Role.CONTROL])
    model.switch_row('stage/x', 'stage/gain')
    rows = common.rows[Role.CONTROL]
    assert rows[1] is before[1] and rows[0] is host.device('stage').rows['gain'].toolbar


def test_a_row_s_source_button_names_its_key(host):
    host, model, common, area = host
    keys = []
    host.source_clicked.connect(keys.append)
    row = host.device('stage').rows['x']
    for placement in (Placement.COMMON, Placement.DEVICE):  # among legacy modules, or under its device's header
        model.set_placement('stage/x', placement)
        assert row.get_action('x_source').action.isVisible()
        row.source_button.click()
    assert keys == ['stage/x', 'stage/x']


def test_a_row_s_gear_shows_its_quantity_s_settings_and_its_wait_time_drives_its_grab(host, qtbot):
    host, model, common, area = host
    device = host.device('stage')
    row = device.rows['power']
    model.instrument('stage').initialize(False)  # closed: the gear still works
    gear = row.get_action('power_settings')
    assert gear.isEnabled()
    gear.trigger()
    settings = device.quantity_settings['power']
    assert settings.shown and settings.entry('wait_time').value() == \
        model.quantity_setting('stage/power', 'wait_time')
    settings.entry('wait_time').setValue(35)  # edited in the tree: the model's
    assert model.quantity_setting('stage/power', 'wait_time') == 35
    model.instrument('stage').initialize(True)
    qtbot.waitUntil(lambda: model.instrument('stage').initialized, timeout=3000)
    row.get_action('power_grab').trigger()
    assert row.controller._polled['power'].period_ms == 35
    model.set_quantity_setting('stage/power', 'wait_time', 60)  # from the model: the grab goes on with it
    assert row.controller._polled['power'].period_ms == 60
    assert settings.entry('wait_time').value() == 60
    settings.widget.sig_close.emit()  # its panel closed: the gear follows
    assert not gear.isChecked() and not settings.shown
    row.get_action('power_grab').trigger()


def test_a_row_s_gear_sets_its_quantity_s_timeout(host):
    host, model, common, area = host
    device = host.device('stage')
    controller = device.instrument.controller
    device.rows['x'].get_action('x_settings').trigger()
    timeout = device.quantity_settings['x'].entry('timeout')
    assert timeout.value() == controller.default_timeout('x')  # a control: the time to reach its target
    assert model.quantity_setting('stage/x', 'timeout') is None
    timeout.setValue(12.5)  # edited in the tree: the model's and the controller's
    assert model.quantity_setting('stage/x', 'timeout') == 12.5
    assert controller.timeout('x') == 12.5
    model.set_quantity_setting('stage/x', 'timeout', 3.0)  # from the model: the controller and the tree follow
    assert controller.timeout('x') == 3.0 and timeout.value() == 3.0
    timeout.setValue(controller.default_timeout('x'))  # its default typed back: no setting, the default again
    assert model.quantity_setting('stage/x', 'timeout') is None
    model.set_quantity_setting('stage/x', 'timeout', 4.0)
    model.set_quantity_setting('stage/x', 'timeout', None)  # back to its default from the model
    assert controller.timeout('x') == controller.default_timeout('x') == timeout.value()


def test_a_row_s_gear_sets_its_control_s_epsilon_in_its_units(host):
    host, model, common, area = host
    device = host.device('stage')
    controller = device.instrument.controller
    device.rows['x'].get_action('x_settings').trigger()
    epsilon = device.quantity_settings['x'].entry('epsilon')
    assert epsilon.value() == controller.default_epsilon('x') and epsilon.opts['suffix'] == 'mm'
    epsilon.setValue(0.02)  # edited in the tree: the model's and the controller's
    assert model.quantity_setting('stage/x', 'epsilon') == 0.02 and controller.epsilon('x') == 0.02
    model.set_quantity_setting('stage/x', 'epsilon', 0.5)  # from the model: the controller and the tree follow
    assert controller.epsilon('x') == 0.5 and epsilon.value() == 0.5
    epsilon.setValue(controller.default_epsilon('x'))  # its declared one typed back: no setting
    assert model.quantity_setting('stage/x', 'epsilon') is None


def test_a_row_without_a_readback_has_no_epsilon(host):
    host, model, common, area = host
    device = host.device('stage')
    device.rows['power'].get_action('power_settings').trigger()
    assert 'epsilon' not in device.quantity_settings['power'].tree.names


def test_an_epsilon_loads_with_the_device_and_is_kept_when_removed(registry, qtbot):
    area = DockArea()
    qtbot.addWidget(area)
    model = InstrumentsModel()
    host = DeviceHost(model, FakeCommonDocks(), area)  # noqa: F841 - kept alive: it applies the settings
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=2), Stage)
    model.add(DeviceInstrument(controller, 'stage'), in_use=set(), quantity_settings={'x': {'epsilon': 0.3}})
    assert controller.epsilon('x') == 0.3
    for instrument in list(model.instruments):
        model.remove(instrument)
    assert controller.epsilon('x') == 0.3  # the controller's: whoever uses it next applies their own


def test_a_measurement_s_timeout_is_its_read_timeout(host):
    host, model, common, area = host
    device = host.device('stage')
    device.rows['power'].get_action('power_settings').trigger()
    timeout = device.quantity_settings['power'].entry('timeout')
    assert timeout.value() == device.instrument.controller.default_timeout('power')
    assert 'reading' in timeout.opts['tip']


def test_a_timeout_reaches_the_controller_of_a_row_not_shown(registry, qtbot):
    area = DockArea()
    qtbot.addWidget(area)
    model = InstrumentsModel()
    host = DeviceHost(model, FakeCommonDocks(), area)
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=1), Stage)
    model.add(DeviceInstrument(controller, 'stage'), in_use=set(), quantity_settings={'x': {'timeout': 7.0}})
    assert controller.timeout('x') == 7.0
    for instrument in list(model.instruments):
        model.remove(instrument)
    assert controller.timeout('x') == 7.0  # removed: not reset, whoever uses the controller next applies their own



def test_a_row_s_gear_sets_its_control_s_bounds(host):
    host, model, common, area = host
    device = host.device('stage')
    controller = device.instrument.controller
    device.rows['x'].get_action('x_settings').trigger()
    bounds = device.quantity_settings['x'].tree.child('bounds')
    assert not bounds.child('on').value() and (bounds.child('lo').value(), bounds.child('hi').value()) == (0, 10)
    bounds.child('lo').setValue(2.0)
    bounds.child('hi').setValue(8.0)
    assert controller.bounds('x') is None  # not set until ticked
    bounds.child('on').setValue(True)
    assert controller.bounds('x') == (2.0, 8.0)
    assert json.loads(model.quantity_setting('stage/x', 'bounds')) == [2.0, 8.0]
    assert device.rows['x'].value_widgets['x'].maximum() == 8.0  # the row's spinbox follows
    model.set_quantity_setting('stage/x', 'bounds', '[1, 3]')  # from the model: the controller and the tree follow
    assert controller.bounds('x') == (1, 3) and bounds.child('hi').value() == 3
    bounds.child('on').setValue(False)
    assert controller.bounds('x') is None and model.quantity_setting('stage/x', 'bounds') is None


def test_min_above_max_leaves_the_bounds_unchanged(host):
    host, model, common, area = host
    device = host.device('stage')
    device.rows['x'].get_action('x_settings').trigger()
    bounds = device.quantity_settings['x'].tree.child('bounds')
    bounds.child('on').setValue(True)
    bounds.child('lo').setValue(9.0)
    bounds.child('hi').setValue(1.0)
    assert device.instrument.controller.bounds('x') == (9.0, 10.0)


def test_a_measurement_s_settings_have_no_bounds(host):
    host, model, common, area = host
    device = host.device('stage')
    device.rows['power'].get_action('power_settings').trigger()
    assert 'bounds' not in [child.name() for child in device.quantity_settings['power'].tree.children()]


class Switch(Device):
    mode = control(values=['internal', 'external', 'burst'])

    def open(self, settings):
        pass

    def close(self):
        pass

    def write(self, name, value):
        pass

    def read(self, names):
        return _Reading(names)


def test_a_discrete_control_s_gear_ticks_its_allowed_values(registry, qtbot):
    area = DockArea()
    qtbot.addWidget(area)
    model = InstrumentsModel()
    host = DeviceHost(model, FakeCommonDocks(), area)
    controller = registry.attach(DeviceKey(hardware_class=Switch, controller_id=2), Switch)
    model.add(DeviceInstrument(controller, 'switch'), in_use={'mode'})
    device = host.device('switch')
    device.rows['mode'].get_action('mode_settings').trigger()
    allowed = device.quantity_settings['mode'].tree.child('bounds')
    assert [child.title() for child in allowed.children()] == ['internal', 'external', 'burst']
    allowed.child('value2').setValue(False)
    assert controller.bounds('mode') == ['internal', 'external']
    assert json.loads(model.quantity_setting('switch/mode', 'bounds')) == ['internal', 'external']
    selector = device.rows['mode'].value_widgets['mode']
    assert [selector.model().item(i).isEnabled() for i in range(3)] == [True, True, False]
    allowed.child('value2').setValue(True)  # all allowed again: no bounds
    assert controller.bounds('mode') is None and model.quantity_setting('switch/mode', 'bounds') is None
    for instrument in list(model.instruments):
        model.remove(instrument)


def test_bounds_reach_the_controller_of_a_row_not_shown(registry, qtbot):
    area = DockArea()
    qtbot.addWidget(area)
    model = InstrumentsModel()
    host = DeviceHost(model, FakeCommonDocks(), area)
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=3), Stage)
    model.add(DeviceInstrument(controller, 'stage'), in_use=set(), quantity_settings={'x': {'bounds': '[1, 4]'}})
    assert controller.limits('x') == (1, 4)
    for instrument in list(model.instruments):
        model.remove(instrument)
    assert controller.bounds('x') == (1, 4)  # removed: not reset


def test_bounds_that_cannot_be_read_are_dropped_with_a_warning(registry, qtbot, caplog):
    area = DockArea()
    qtbot.addWidget(area)
    model = InstrumentsModel()
    host = DeviceHost(model, FakeCommonDocks(), area)
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=4), Stage)
    model.add(DeviceInstrument(controller, 'stage'), in_use=set(), quantity_settings={'x': {'bounds': 'nope'}})
    assert controller.bounds('x') is None and 'keeps its bounds' in caplog.text
    for instrument in list(model.instruments):
        model.remove(instrument)

def test_removing_a_row_closes_its_quantity_s_settings(host):
    host, model, common, area = host
    device = host.device('stage')
    device.rows['power'].get_action('power_settings').trigger()
    model.set_in_use('stage/power', False)
    assert 'power' not in device.quantity_settings


def test_the_device_dock_header_plus_menu_shows_and_hides_rows(host):
    host, model, common, area = host
    bar = host.device('stage').bar
    menu = bar.rows_button.menu()
    menu.aboutToShow.emit()
    entries = {action.text(): action for action in menu.actions() if not action.isSeparator()}
    assert set(entries) == {'X', 'Gain', 'Power'}  # every row of the device, by role
    assert entries['X'].isChecked() and not entries['Gain'].isChecked()
    entries['Gain'].trigger()
    assert model.is_in_use('stage/gain') and 'gain' in host.device('stage').rows
    menu.aboutToShow.emit()
    entries = {action.text(): action for action in menu.actions() if not action.isSeparator()}
    entries['Power'].trigger()
    assert not model.is_in_use('stage/power') and 'power' not in host.device('stage').rows


def test_the_device_dock_header_is_the_device_s(host):
    host, model, common, area = host
    model.set_device_placement(model.instrument('stage'), Placement.DEVICE)
    device = host.device('stage')
    assert device.rows_block.layout.itemAt(0).widget() is device.bar.toolbar
    device.bar.get_action('show_settings').trigger()  # its Settings is the device's
    assert model.instrument('stage').settings_shown
    assert device.bar.get_action('show_settings').isChecked()


def test_the_device_dock_header_grabs_the_rows_of_its_dock(host):
    """Snap all and Grab all in the device dock's header, as in a standalone DeviceWindow: on the rows of that dock,
    not on those of the device placed with the other modules; a dock made again acts on its own rows"""
    host, model, common, area = host
    model.set_placement('stage/x', Placement.DEVICE)
    device = host.device('stage')
    grab_all = device.bar.get_action('grab_all')
    assert grab_all.isVisible() and grab_all.isEnabled()  # the device is open
    grab_all.trigger()
    assert device.rows['x'].get_action('x_readback_grab').isChecked()
    assert not device.rows['power'].get_action('power_grab').isChecked()  # in the common docks
    grab_all.trigger()
    assert not device.rows['x'].get_action('x_readback_grab').isChecked()

    model.set_placement('stage/x', Placement.COMMON)  # the dock goes
    model.set_placement('stage/power', Placement.DEVICE)  # and is made again
    grab_all.trigger()
    assert device.rows['power'].get_action('power_grab').isChecked()
    assert not device.rows['x'].get_action('x_readback_grab').isChecked()
    grab_all.trigger()


def test_a_dock_drops_the_columns_none_of_its_rows_fills(host):
    host, model, common, area = host
    device = host.device('stage')
    power = device.rows['power']  # a measurement: no value box, no slider
    assert not power.get_action('power_value_slot').action.isVisible()
    assert not power.get_action('power_slider_slot').action.isVisible()
    model.set_in_use('stage/gain', True)  # a control without a readback: no display, but a value box
    gain = device.rows['gain']
    assert gain.used_slots == {'value'}
    x = device.rows['x']
    assert x.used_slots == {'display', 'value'}  # its readback's display, no slider declared
    assert gain.get_action('gain_display_slot').action.isVisible()  # kept: x fills it in the same dock
    model.set_in_use('stage/x', False)
    line_up([gain.alignment])  # as the common dock does
    assert gain.alignment['value'].maximumWidth() == 0  # still there for a legacy module's row, but without any room
    model.set_placement('stage/gain', Placement.DEVICE)  # with rows of its device only: dropped
    assert not device.rows['gain'].get_action('gain_display_slot').action.isVisible()


def test_show_graph_opens_and_closes_a_viewer(host):
    host, model, common, area = host
    device = host.device('stage')
    show_graph(host, 'power', 'power')
    assert {name: title for name, (title, _) in common.viewers.items()} == {'stage/power': 'stage/Power'}
    assert device.open_viewers['power'].viewer.listening
    show_graph(host, 'x', 'x_readback')  # a control's graph is its readback's
    assert set(common.viewers) == {'stage/power', 'stage/x_readback'}
    show_graph(host, 'power', 'power')
    assert set(common.viewers) == {'stage/x_readback'} and 'power' not in device.open_viewers
    assert model.is_in_use('stage/power')  # the tick is the row's, not the graph's


def test_show_graph_of_a_control_without_readback(host):
    host, model, common, area = host
    model.set_in_use('stage/gain', True)
    show_graph(host, 'gain', 'gain')
    assert set(common.viewers) == {'stage/gain'}


def test_unticking_a_row_closes_its_viewers(host):
    host, model, common, area = host
    show_graph(host, 'x', 'x_readback')
    model.set_in_use('stage/x', False)
    assert common.viewers == {} and host.device('stage').open_viewers == {}
    model.set_in_use('stage/x', True)  # back, with its graph closed
    assert not host.device('stage').rows['x'].get_action('x_readback_show_graph').isChecked()


def test_placing_a_device_in_its_own_dock(host):
    host, model, common, area = host
    show_graph(host, 'power', 'power')
    show_graph(host, 'x', 'x_readback')
    model.set_device_placement(model.instrument('stage'), Placement.DEVICE)
    device = host.device('stage')
    assert device.dock is not None and 'stage' in area.docks
    assert row_names(common, Role.CONTROL) == [] and row_names(common, Role.MEASUREMENT) == []
    assert common.viewers == {}  # the viewers went with their rows
    assert device.rows_block.layout.count() == 3 and device.viewers.layout.count() == 2  # its header, 2 rows
    assert all(slot.viewer.listening for slot in device.open_viewers.values())

    model.set_placement('stage/power', Placement.COMMON)  # one row back with the detectors
    assert row_names(common, Role.MEASUREMENT) == ['power'] and set(common.viewers) == {'stage/power'}
    dock = device.dock
    assert dock is not None
    model.set_placement('stage/x', Placement.COMMON)  # nothing left in it: the device dock goes
    assert device.dock is None


def test_closing_from_the_panel_stops_the_grabs(host, qtbot):
    host, model, common, area = host
    row = host.device('stage').rows['power']
    grab = row.get_action('power_grab')
    grab.trigger()
    assert grab.isChecked()
    model.instrument('stage').initialize(False)  # the panel's Ini. button, or Close all
    assert not grab.isChecked()


def test_closing_a_shared_device_unchecks_the_grabs_of_all_its_users(host, registry, qtbot):
    host, model, common, area = host
    key = DeviceKey(hardware_class=Stage, controller_id=0)
    twin = DeviceInstrument(registry.attach(key, Stage), 'twin')
    model.add(twin, in_use={'power'})
    grabs = [host.device(title).rows['power'].get_action('power_grab') for title in ('stage', 'twin')]
    for grab in grabs:
        grab.trigger()
    assert [grab.isChecked() for grab in grabs] == [True, True]

    model.instrument('stage').initialize(False)

    assert [grab.isChecked() for grab in grabs] == [False, False]
    qtbot.waitUntil(lambda: not twin.initialized, timeout=2000)
    twin.initialize(True)  # both resume, as a device's grabs do when it opens again
    qtbot.waitUntil(lambda: [grab.isChecked() for grab in grabs] == [True, True], timeout=2000)


def test_removing_the_device_removes_everything(host):
    host, model, common, area = host
    show_graph(host, 'power', 'power')
    model.set_placement('stage/x', Placement.DEVICE)
    model.remove(model.instrument('stage'))
    assert common.rows == {Role.CONTROL: [], Role.MEASUREMENT: []} and common.viewers == {}


def test_a_removed_device_is_freed(host, qtbot):
    """Its controller stays attached here, as when another device shares it: it must not keep the device alive.
    On PySide6, slots capturing the device made cycles the garbage collector cannot see."""
    host, model, common, area = host
    instrument = model.instrument('stage')
    model.set_in_use('stage/gain', True)
    show_graph(host, 'power', 'power')
    instrument.show_settings(True)
    model.set_device_placement(instrument, Placement.DEVICE)
    device = host.device('stage')
    for menu in device.bar.toolbar.findChildren(QtWidgets.QMenu):
        menu.aboutToShow.emit()  # the rows menu: its actions are connected to the host
    freed = [weakref.ref(obj) for obj in (instrument, device, device.bar, device.bar.settings_tree,
                                          *device.rows.values())]
    del device
    model.remove(instrument)
    del instrument
    for _ in range(2):
        qtbot.wait(10)  # the deferred deletions
        gc.collect()
    assert [ref() for ref in freed if ref() is not None] == []


def test_a_device_shows_its_settings_in_the_settings_dock(host, qtbot):
    host, model, common, area = host
    from pymodaq_gui.utils import Dock
    settings_dock = Dock('Settings')
    area.addDock(settings_dock)
    host.settings_dock = settings_dock
    instrument = model.instrument('stage')
    instrument.show_settings(True)
    device = host.device('stage')
    assert device.settings_panel.widget in settings_dock.widgets  # attached by default
    assert device.bar.get_action('show_settings').isChecked()
    instrument.show_settings(False)
    assert not instrument.settings_shown and not device.bar.get_action('show_settings').isChecked()


# ── In the Dashboard ─────────────────────────────────────────────────────────


def placed_docks(dashboard) -> dict:
    """The docks in the Dashboard's dock area. Not ``dockarea.docks``: a closed pyqtgraph ``Dock`` is in a reference
    cycle (its ``dockdrop`` and ``label`` point back to it), so it stays in that weak dictionary until a collection"""
    return dashboard.dockarea.findAll()[1]


@pytest.fixture
def dashboard(qtbot, monkeypatch):
    import qt_themes
    from pymodaq_utils.config import GlobalConfig
    from pymodaq.dashboard import create_load_dashboard
    config = GlobalConfig()
    qt_themes.set_theme(theme=config('gui', 'style', 'theme')[0], style=config('gui', 'style', 'style')[0])
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'stage': Stage}[name])
    shared_ui, dashboard = create_load_dashboard()
    qtbot.addWidget(shared_ui.mainwindow)
    yield dashboard
    shared_ui.quit_fun()


def test_the_dashboard_loads_places_and_removes_devices(dashboard, qtbot, tmp_path):
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=41,
                                                 settings_state={'children': {'port': {'value': 'COM3'},
                                                                              'speed': {'value': 3.0}}},
                                                 in_use={'x', 'power', 'vanished'})])
    qtbot.waitUntil(lambda: stage.initialized, timeout=3000)
    assert stage.controller.settings['port'] == 'COM3'  # the experiment's connection setting
    assert stage.controller.settings['speed'] == 10.0  # the tuning is the states'
    assert dashboard.devices == [stage]
    assert dashboard.instruments_model.in_use(stage) == ['stage/power', 'stage/x']
    assert dashboard.compact_actuator_manager is not None and dashboard.compact_detector_manager is not None
    dashboard.device_host.device('stage').rows['power'].get_action('power_show_graph').trigger()
    assert 'stage/power' in placed_docks(dashboard)

    dashboard.instruments_model.set_device_placement(stage, Placement.DEVICE)
    assert 'stage' in placed_docks(dashboard) and 'stage/power' not in placed_docks(dashboard)
    assert dashboard.compact_actuator_manager is None  # its only row went to the device dock
    layout = tmp_path / 'with_device.dock'
    dashboard.save_layout_state(layout)
    assert json.loads(layout.read_text())['device_placement'] == {
        'stage/power': 'device', 'stage/x': 'device', 'stage/gain': 'device'}

    dashboard.instruments_model.set_device_placement(stage, Placement.COMMON)
    auto_saved = []
    dashboard.save_layout_state = lambda file=None: auto_saved.append(file)
    dashboard.load_layout_state(layout)
    assert set(dashboard.instruments_model.placements().values()) == {'device'}
    assert auto_saved == []  # applying a layout does not overwrite the experiment's own while it is half done

    key = DeviceKey(hardware_class=Stage, controller_id=41)
    assert DeviceRegistry.get().ref_count(key) == 1
    dashboard.remove_devices()
    assert dashboard.devices == [] and DeviceRegistry.get().ref_count(key) == 0


def test_a_devices_quantities_are_in_the_modules_manager(dashboard):
    from pymodaq.utils.dashboard_mixin import DashboardMixin
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=44)])
    manager = dashboard.modules_manager
    assert manager.actuators_name == ['stage/enable', 'stage/x', 'stage/gain']  # 'enable', discrete: by index
    assert manager.detectors_name == ['stage/power', 'stage/x_readback']
    assert dashboard.actuators_modules == [] and dashboard.detector_modules == []  # the control modules only

    class Extension(DashboardMixin):  # an extension, its own modules manager by default
        pass
    extension = Extension()
    extension.init_dashboard(dashboard)  # an extension's own modules manager sees them
    assert extension.modules_manager.actuators_name == ['stage/enable', 'stage/x', 'stage/gain']

    dashboard.remove_devices()
    assert manager.actuators_name == [] and manager.detectors_name == []


def test_a_row_s_source_button_shows_the_experiment_dock_at_its_quantity(dashboard):
    dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=45, in_use={'x'})])
    dashboard.show_instruments(False)
    dashboard.device_host.device('stage').rows['x'].source_button.click()
    assert not dashboard.instruments_dock.isHidden() and dashboard.is_action_checked('show_instruments')
    [item] = list(dashboard.instruments_panel.item_param('stage/x').items)
    assert dashboard.instruments_panel.tree.currentItem() is item


def test_the_dock_s_lock_and_grab_all_reach_device_rows(dashboard, qtbot):
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=46,
                                                 in_use={'x', 'power'})])
    qtbot.waitUntil(lambda: stage.initialized, timeout=3000)
    rows = dashboard.device_host.device('stage').rows
    detectors = dashboard.compact_detector_manager
    detectors.get_action('grab').trigger()  # grab all
    assert rows['power'].get_action('power_grab').isChecked()
    detectors.get_action('grab').trigger()
    assert not rows['power'].get_action('power_grab').isChecked()
    dashboard.compact_actuator_manager.get_action('lock').trigger()
    assert not rows['x'].value_widgets['x'].isEnabled()
    assert rows['power'].get_action('power_read').isEnabled()  # another dock, its own lock
    dashboard.compact_actuator_manager.get_action('lock').trigger()
    assert rows['x'].value_widgets['x'].isEnabled()


def test_row_names_load_from_and_are_written_to_the_experiment(dashboard):
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=47, in_use={'x'},
                                                 names={'x': 'Delay', 'vanished': 'Gone'})])
    model = dashboard.instruments_model
    assert model.row_name('stage/x') == 'Delay' and model.row_name('stage/power') == 'stage Power'
    written = []
    dashboard.experiment_manager.set_device_row_name = lambda key, name: written.append((key, name))
    model.set_row_name('stage/power', 'Laser power')
    model.set_row_name('stage/x', '')
    assert written == [('stage/power', 'Laser power'), ('stage/x', '')]


def test_a_switched_row_keeps_its_place_and_the_lock_in_the_dashboard(dashboard, qtbot):
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=48, in_use={'x'})])
    qtbot.waitUntil(lambda: stage.initialized, timeout=3000)
    actuators = dashboard.compact_actuator_manager
    actuators.get_action('lock').trigger()
    index = list(actuators._rows).index(dashboard.device_host.device('stage').rows['x'].toolbar)
    dashboard.instruments_model.switch_row('stage/x', 'stage/gain')
    gain = dashboard.device_host.device('stage').rows['gain']
    assert list(actuators._rows).index(gain.toolbar) == index
    assert not gain.value_widgets['gain'].isEnabled()  # locked, as the dock is
    actuators.get_action('lock').trigger()
    assert gain.value_widgets['gain'].isEnabled()


def test_a_module_added_by_the_user_is_named_and_written_in_the_loaded_experiment(dashboard, qtbot):
    from pymodaq.utils.managers.experiment.experiment_manager import legacy_details
    dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=49)])
    creator = dashboard.module_creator
    answers, told, suggested = ['stage', 'My camera'], [], []
    creator.ask_name = lambda suggestion: (suggested.append(suggestion), answers.pop(0))[1]
    creator.tell = told.append
    creator._add_detector(['DAQ0D', 'Mock', 'Master'])
    assert suggested[0] == 'Mock' and len(told) == 1  # 'stage' is a device's title: refused, asked again
    qtbot.waitUntil(lambda: 'My camera' in dashboard.modules_manager.detectors_name, timeout=10000)
    qtbot.waitUntil(lambda: dashboard.experiment_manager.loaded is not None and
                    bool(legacy_details(dashboard.experiment_manager.loaded, 'My camera')), timeout=5000)
    details = dict(legacy_details(dashboard.experiment_manager.loaded, 'My camera'))
    assert details['Type:'] == 'Mock' and details['Dim:'] == 'DAQ0D' and details['Controller Status:'] == 'Master'
    assert dashboard.experiment_manager.has_unsaved_loaded()


def test_a_module_removed_by_the_user_leaves_the_loaded_experiment(dashboard, qtbot):
    from pymodaq.utils.managers.experiment.experiment_manager import legacy_details
    dashboard.experiment_manager.execute_entry()  # the default experiment's legacy modules
    qtbot.waitUntil(lambda: dashboard.experiment_manager.entry_applied, timeout=20000)
    loaded = dashboard.experiment_manager.loaded
    [module] = [module for module in dashboard.modules_manager.actuators_all if module.title == 'Theta']
    assert legacy_details(loaded, 'Theta')
    module.ui.get_action('remove').trigger()
    assert legacy_details(loaded, 'Theta') == [] and 'Theta' not in [m.title for m in dashboard.modules_manager.actuators_all]
    assert dashboard.experiment_manager.has_unsaved_loaded()


def test_a_plugin_chosen_by_the_user_is_written_in_the_loaded_experiment(dashboard, qtbot):
    from pymodaq.control_modules.instruments import ACTUATOR_NAMES
    from pymodaq.utils.managers.experiment.experiment_manager import legacy_details
    dashboard.experiment_manager.execute_entry()  # the default experiment's legacy modules
    qtbot.waitUntil(lambda: dashboard.experiment_manager.entry_applied, timeout=20000)
    loaded = dashboard.experiment_manager.loaded
    [module] = [module for module in dashboard.modules_manager.actuators_all if module.title == 'Theta']
    before = dict(legacy_details(loaded, 'Theta'))
    other = next(name for name in ACTUATOR_NAMES if name != module.actuator)
    module.actuator = other
    after = dict(legacy_details(loaded, 'Theta'))
    assert after['Type:'] == other
    assert after['Controller ID:'] == before['Controller ID:']  # kept
    assert after['Controller Status:'] == before['Controller Status:']
    assert dashboard.experiment_manager.has_unsaved_loaded()


def test_a_legacy_detail_edited_in_the_dock_is_written_in_the_loaded_experiment(dashboard, qtbot):
    from pymodaq.utils.managers.experiment.experiment_manager import legacy_details
    dashboard.experiment_manager.execute_entry()  # the default experiment's legacy modules
    qtbot.waitUntil(lambda: dashboard.experiment_manager.entry_applied, timeout=20000)
    loaded = dashboard.experiment_manager.loaded
    group = dashboard.instruments_panel.instrument_param(dashboard.instruments_model.instrument('Theta'))
    details = group.child('details')
    theta = details.child('Theta') if 'Theta' in [child.name() for child in details.children()] else details
    [open_at_load] = [child for child in theta.children() if child.title() == 'Init?:']
    open_at_load.setValue(not open_at_load.value())
    assert dict(legacy_details(loaded, 'Theta'))['Init?:'] == open_at_load.value()
    assert dashboard.experiment_manager.has_unsaved_loaded()


def test_removing_a_master_removes_its_slaves_once_confirmed(dashboard, qtbot):
    from pymodaq.utils.managers.experiment.experiment_manager import legacy_details
    dashboard.experiment_manager.execute_entry()  # the default experiment's legacy modules
    qtbot.waitUntil(lambda: dashboard.experiment_manager.entry_applied, timeout=20000)
    creator = dashboard.module_creator
    creator.ask_name = lambda suggestion: 'Theta slave'
    creator._add_actuator(['Mock', 'default_axis', 'Slave', 'Theta'])
    qtbot.waitUntil(lambda: 'Theta slave' in [m.title for m in dashboard.actuators_modules], timeout=10000)
    loaded = dashboard.experiment_manager.loaded
    qtbot.waitUntil(lambda: bool(legacy_details(loaded, 'Theta slave')), timeout=5000)
    [theta] = [m for m in dashboard.actuators_modules if m.title == 'Theta']
    asked = []
    creator.confirm_remove_with_slaves = lambda master, slaves: (asked.append((master, slaves)), False)[1]
    theta.ui.get_action('remove').trigger()  # cancelled: nothing removed
    assert asked == [('Theta', ['Theta slave'])] and legacy_details(loaded, 'Theta')
    creator.confirm_remove_with_slaves = lambda master, slaves: True
    theta.ui.get_action('remove').trigger()
    titles = [m.title for m in dashboard.actuators_modules]
    assert 'Theta' not in titles and 'Theta slave' not in titles
    assert legacy_details(loaded, 'Theta') == [] and legacy_details(loaded, 'Theta slave') == []



def test_the_panel_removes_a_master_and_its_slaves_asking_once(dashboard, qtbot):
    from pymodaq.utils.managers.experiment.experiment_manager import legacy_details
    dashboard.experiment_manager.execute_entry()  # the default experiment's legacy modules
    qtbot.waitUntil(lambda: dashboard.experiment_manager.entry_applied, timeout=20000)
    creator = dashboard.module_creator
    creator.ask_name = lambda suggestion: 'Theta slave'
    creator._add_actuator(['Mock', 'default_axis', 'Slave', 'Theta'])
    qtbot.waitUntil(lambda: 'Theta slave' in [m.title for m in dashboard.actuators_modules], timeout=10000)
    loaded = dashboard.experiment_manager.loaded
    qtbot.waitUntil(lambda: bool(legacy_details(loaded, 'Theta slave')), timeout=5000)
    panel = dashboard.instruments_panel
    asked = []
    panel.confirm_remove = lambda title, along: asked.append((title, along)) or True
    creator.confirm_remove_with_slaves = lambda master, slaves: pytest.fail('asked a second time')
    panel.instrument_param(dashboard.instruments_model.instrument('Theta')).request_remove()
    assert asked == [('Theta', ['Theta slave'])]
    titles = [m.title for m in dashboard.actuators_modules]
    assert 'Theta' not in titles and 'Theta slave' not in titles
    assert legacy_details(loaded, 'Theta') == [] and legacy_details(loaded, 'Theta slave') == []

def test_adding_a_module_can_be_cancelled(dashboard):
    dashboard.module_creator.ask_name = lambda suggestion: None
    loaders = []
    dashboard.module_creator.load_created_modules = lambda *args, **kwargs: loaders.append(args)
    dashboard.module_creator._add_detector(['DAQ0D', 'Mock', 'Master'])
    assert loaders == []


def test_quantity_settings_load_from_and_are_written_to_the_experiment(dashboard):
    dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=50,
                                       quantity_settings={'power': {'wait_time': 40}})])
    model = dashboard.instruments_model
    assert model.quantity_setting('stage/power', 'wait_time') == 40
    written = []
    dashboard.experiment_manager.set_device_quantity_setting = lambda *change: written.append(change)
    model.set_quantity_setting('stage/x', 'wait_time', 15)
    assert written == [('stage/x', 'wait_time', 15)]


def test_a_timeout_loads_from_and_is_written_to_the_experiment(dashboard):
    dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=51,
                                       quantity_settings={'x': {'timeout': 9.0}})])
    controller = dashboard.instruments_model.instrument('stage').controller
    assert controller.timeout('x') == 9.0
    written = []
    dashboard.experiment_manager.set_device_quantity_setting = lambda *change: written.append(change)
    dashboard.instruments_model.set_quantity_setting('stage/x', 'timeout', 2.0)
    assert written == [('stage/x', 'timeout', 2.0)] and controller.timeout('x') == 2.0



def test_bounds_load_from_and_are_written_to_the_experiment(dashboard):
    dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=54,
                                       quantity_settings={'x': {'bounds': '[2.0, 6.0]'}})])
    controller = dashboard.instruments_model.instrument('stage').controller
    assert controller.limits('x') == (2.0, 6.0)
    written = []
    dashboard.experiment_manager.set_device_quantity_setting = lambda *change: written.append(change)
    dashboard.instruments_model.set_quantity_setting('stage/x', 'bounds', '[3.0, 4.0]')
    assert written == [('stage/x', 'bounds', '[3.0, 4.0]')] and controller.limits('x') == (3.0, 4.0)

def test_a_title_already_taken_is_not_loaded(dashboard):
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=42)])
    assert dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=43)]) == []
    assert dashboard.devices == [stage]
    assert DeviceRegistry.get().ref_count(DeviceKey(hardware_class=Stage, controller_id=43)) == 0
    dashboard.remove_devices()


def test_a_device_that_cannot_be_loaded_is_skipped(dashboard):
    assert dashboard.load_devices([DeviceInfo(title='nope', device='not_installed')]) == []
    assert dashboard.devices == []


def test_legacy_modules_appear_in_the_panel(dashboard, qtbot):
    dashboard.experiment_manager.execute_entry()  # the default experiment's legacy modules
    qtbot.waitUntil(lambda: dashboard.experiment_manager.entry_applied, timeout=20000)
    titles = {instrument.title for instrument in dashboard.instruments_model.legacy}
    assert titles and titles == {group[0].title for group in
                                 group_legacy_modules(dashboard.modules_manager.modules_all)}


@pytest.mark.parametrize('kind', ['move', 'viewer'])
def test_the_ini_of_a_legacy_module_follows_it_opened_and_closed(dashboard, qtbot, kind):
    """The panel's Ini. button shows whether the module is open: a DAQ_Viewer closed from the panel left it checked"""
    dashboard.experiment_manager.execute_entry()  # the default experiment's legacy modules
    qtbot.waitUntil(lambda: dashboard.experiment_manager.entry_applied, timeout=20000)
    role = Role.CONTROL if kind == 'move' else Role.MEASUREMENT
    instrument = next(instrument for instrument in dashboard.instruments_model.legacy
                      if instrument.items[0].role == role)
    instrument.initialize(False)
    qtbot.waitUntil(lambda: not instrument.initialized, timeout=5000)
    group = dashboard.instruments_panel.instrument_param(instrument)
    for opened in (True, False, True):
        instrument.initialize(opened)
        qtbot.waitUntil(lambda: instrument.initialized == opened, timeout=5000)
        qtbot.wait(100)  # what the module announces next
        assert group.opts['initialized'] == opened


def test_the_dashboard_tools_skip_device_quantities(dashboard, qtbot):
    """The ROI and state managers walk every module of the Dashboard: a device's quantities have neither viewers
    nor settings of their own, they are left out until those tools are ported"""
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=42, do_init=True)])
    qtbot.waitUntil(lambda: stage.initialized, timeout=3000)
    assert 'stage/power' in dashboard.modules_manager.detectors_name  # what the extensions see

    dashboard.roi_manager.update_viewer_list_from_dashboard()  # raised AttributeError: no 'viewers'
    assert not any(name.startswith('stage/') for name in dashboard.roi_manager.settings['viewers']['all_items'])
    dashboard.state_manager.show()  # raised AttributeError: no 'settings'
    dashboard.remove_devices()


# ── Settings entries the user makes quantities ───────────────────────────────

def test_the_settings_tree_menu_makes_an_entry_a_quantity_shown_in_a_row(host):
    host, model, common, area = host
    device = host.device('stage')
    bar = device.bar
    assert [text for text, _ in bar.setting_menu_entries('port')] == []  # a string: no range or values
    entries = dict(bar.setting_menu_entries('speed'))
    assert list(entries) == ['Use as a control', 'Use as a measurement']
    entries['Use as a control']()
    assert model.item('stage/speed').label == 'Speed'
    assert model.is_in_use('stage/speed') and 'speed' in device.rows  # the user asked for it: shown
    assert model.placement('stage/speed') == Placement.COMMON
    assert [text for text, _ in bar.setting_menu_entries('speed')] == ['Stop using as a quantity']


def test_stopping_takes_its_row_and_its_state_away(host):
    host, model, common, area = host
    device = host.device('stage')
    dict(device.bar.setting_menu_entries('speed'))['Use as a measurement']()
    model.set_row_name('stage/speed', 'Velocity')
    dict(device.bar.setting_menu_entries('speed'))['Stop using as a quantity']()
    assert 'speed' not in device.rows and 'speed' not in device.quantities
    assert 'stage/speed' not in [item.key for item in model.items()]
    assert not model.is_name_taken('Velocity')


def test_a_quantity_driven_by_a_run_is_not_stopped(host):
    host, model, common, area = host
    bar = host.device('stage').bar
    controller = bar.controller
    controller.add_setting_quantity('speed')
    controller.claim(['speed'], 'scan')
    dict(bar.setting_menu_entries('speed'))['Stop using as a quantity']()
    assert 'speed' in [q.name for q in controller.setting_quantities]
    assert 'scan' in bar.status_label.text()
    controller.release(['speed'], 'scan')


def test_settings_made_quantities_are_written_to_and_load_from_the_experiment(dashboard):
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=52,
                                                 setting_quantities={'speed': 'control'}, in_use={'speed'})])
    model = dashboard.instruments_model
    assert 'speed' in [q.name for q in stage.controller.setting_quantities]
    assert model.is_in_use('stage/speed')
    written = []
    dashboard.experiment_manager.set_device_setting_quantities = lambda *change: written.append(change)
    stage.controller.remove_setting_quantity('speed')
    assert written == [('stage', {})]
    stage.controller.add_setting_quantity('speed', 'measurement')
    assert written[-1] == ('stage', {'speed': ('measurement', 'Speed')})


class StageWithCooler(Stage):
    def open(self, settings):
        settings.addChild({'title': 'Cooler:', 'name': 'cooler', 'type': 'float', 'value': -20.0})


def test_an_entry_the_plugin_adds_when_it_opens_is_made_a_quantity_then(dashboard, qtbot, monkeypatch):
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'cooled': StageWithCooler}[name])
    [device] = dashboard.load_devices([DeviceInfo(title='cooled', device='cooled', controller_id=53, do_init=False,
                                                  setting_quantities={'cooler': 'control'})])
    assert device.pending_setting_quantities == {'cooler': 'control'}
    device.initialize(True)
    qtbot.waitUntil(lambda: 'cooler' in [q.name for q in device.controller.setting_quantities], timeout=5000)
    assert device.pending_setting_quantities == {}
    assert dashboard.instruments_model.is_in_use('cooled/cooler')


def test_removing_the_device_gives_the_shared_controller_its_declared_quantities_back(registry, qtbot):
    area = DockArea()
    qtbot.addWidget(area)
    model = InstrumentsModel()
    host = DeviceHost(model, FakeCommonDocks(), area)
    controller = registry.attach(DeviceKey(hardware_class=Stage, controller_id=2), Stage)
    controller.add_setting_quantity('speed')
    instrument = model.add(DeviceInstrument(controller, 'stage'))
    model.remove(instrument)
    assert controller.setting_quantities == []


def test_the_extensions_modules_follow_a_settings_entry_made_a_quantity(dashboard):
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=54)])
    manager = dashboard.modules_manager
    removed = []
    manager.modules_removed_signal.connect(lambda: removed.append(True))
    stage.controller.add_setting_quantity('speed')
    assert 'stage/speed' in manager.actuators_name
    modules = {module.name: module for module in dashboard._quantity_modules['stage']}
    assert set(modules) >= {'speed', 'x'}
    x = modules['x']
    stage.controller.remove_setting_quantity('speed')
    assert 'stage/speed' not in manager.actuators_name and removed
    assert dashboard._quantity_modules['stage'].count(x) == 1  # the others are kept, not made again
