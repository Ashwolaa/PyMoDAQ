"""Tests for the pieces of a device's GUI (devices/gui/), each over a real Controller."""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq.control_modules.kind_icons import Kind, kind_icon
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.gui import InstrumentBar, QuantityRow, QuantityViewer
from pymodaq.control_modules.devices.device import Device


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.array([2.5]) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Sensor(Device):
    params: list = []
    temperature = measurement(units='K')
    gain = control(lo=0, hi=10)

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names):
        return _Reading(names)

    def write(self, name, value):
        pass


class Mover(Sensor):
    position = control(lo=0, hi=10, stop='halt')

    def halt(self):
        pass


@pytest.fixture
def registry(qapp):  # the widgets need a QApplication, whichever test comes first
    registry = DeviceRegistry()
    yield registry
    registry.close_all()


@pytest.fixture
def ctrl(registry):
    ctrl = registry.attach(DeviceKey(hardware_class=Sensor, controller_id=0), Sensor)
    ctrl.thread.ini_hardware()
    return ctrl


class TestInstrumentBar:
    """The device's name, Ini., Settings and status line, and its settings tree."""

    @pytest.fixture
    def bar(self, registry, qtbot):  # qtbot: the QApplication, needed when this test is a worker's first
        ctrl = registry.attach(DeviceKey(hardware_class=Sensor, controller_id=10), Sensor)
        bar = InstrumentBar(ctrl, 'Sensor')
        yield bar, ctrl
        bar.dispose()

    def test_ini_opens_and_closes_the_device(self, bar, qtbot):
        bar, ctrl = bar
        bar.get_action('ini').trigger()
        qtbot.waitUntil(lambda: ctrl.connected, timeout=2000)
        assert bar.status_label.text().startswith('open')
        assert bar.get_action('ini').isChecked()
        bar.get_action('ini').trigger()
        qtbot.waitUntil(lambda: not ctrl.connected, timeout=2000)
        assert bar.status_label.text().startswith('closed')

    def test_a_bar_made_for_an_open_device_shows_it_open(self, ctrl, qtbot):
        bar = InstrumentBar(ctrl, 'Sensor')  # a dock or a row shown after the device was opened
        assert bar.status_label.text() == 'open'
        assert bar.get_action('ini').isChecked()
        bar.dispose()

    def test_about_to_close_comes_first(self, bar, qtbot):
        bar, ctrl = bar
        ctrl.thread.ini_hardware()
        seen = []
        ctrl.about_to_close.connect(lambda: seen.append(ctrl.connected))
        bar.close_device()
        assert seen == [True]  # still open when the host is told

    def test_a_device_error_reaches_the_status_line(self, bar):
        bar, ctrl = bar
        ctrl.device_error.emit('bus error')
        assert bar.status_label.text() == 'error: bus error'

    def test_settings_is_the_hosts_to_show(self, bar):
        bar, ctrl = bar
        toggled = []
        bar.settings_toggled.connect(toggled.append)
        bar.get_action('show_settings').trigger()
        assert toggled == [True]
        bar.set_settings_checked(False)  # the host hid them itself
        assert toggled == [True]
        assert not bar.get_action('show_settings').isChecked()

    def test_the_settings_tree_shows_the_controllers_own_settings(self, registry, qtbot):
        class Configurable(Sensor):
            params = [{'name': 'averaging', 'type': 'int', 'value': 1}]

        ctrl = registry.attach(DeviceKey(hardware_class=Configurable, controller_id=11), Configurable)
        bar = InstrumentBar(ctrl, 'Configurable')
        root = bar.settings_tree.topLevelItem(0)  # showTop=False hides the root item, it is still there
        assert root.param is ctrl.settings
        assert root.child(0).param is ctrl.settings.child('averaging')
        bar.dispose()

    def test_dispose_lets_go_of_the_controller(self, bar, qtbot):
        bar, ctrl = bar
        bar.dispose()
        qtbot.wait(10)  # the deferred deletions
        ctrl.device_error.emit('bus error')  # the controller outlives the bar: nothing reaches its deleted status line

    def test_the_connection_settings_can_be_hidden_from_its_tree_only(self, registry, qtbot):
        class Connected(Sensor):
            params = [{'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
                      {'name': 'gain', 'type': 'int', 'value': 1},
                      {'name': 'network', 'type': 'group', 'children': [
                          {'name': 'host', 'type': 'str', 'value': 'here', 'connection': True}]}]

        ctrl = registry.attach(DeviceKey(hardware_class=Connected, controller_id=12), Connected)
        bar, other = InstrumentBar(ctrl, 'Connected'), InstrumentBar(ctrl, 'Connected')
        bar.hide_connection_settings()  # in the Dashboard, the experiment's Details show them

        def hidden(tree, param):
            return [item.isHidden() for item in param.items if item.treeWidget() is tree] == [True]

        settings = ctrl.settings
        assert hidden(bar.settings_tree, settings.child('port'))
        assert not hidden(bar.settings_tree, settings.child('gain'))
        assert hidden(bar.settings_tree, settings.child('network'))  # nothing else in it
        assert not hidden(other.settings_tree, settings.child('port'))  # another tree, as a DeviceWindow's

    def test_the_connection_settings_hide_from_a_tree_already_made(self, registry, qtbot):
        class Connected(Sensor):
            params = [{'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
                      {'name': 'gain', 'type': 'int', 'value': 1}]

        ctrl = registry.attach(DeviceKey(hardware_class=Connected, controller_id=13), Connected)
        bar = InstrumentBar(ctrl, 'Connected')
        tree = bar.settings_tree  # made before, as when the settings were shown first
        bar.hide_connection_settings()
        [port] = [item for item in ctrl.settings.child('port').items if item.treeWidget() is tree]
        [gain] = [item for item in ctrl.settings.child('gain').items if item.treeWidget() is tree]
        assert port.isHidden() and not gain.isHidden()


def make_row(ctrl, name):
    rows, merged = ctrl.capabilities.rows()
    quantity = next(q for q in rows if q.name == name)
    return QuantityRow(ctrl, quantity, merged.get(name, []))


class TestQuantityRow:
    """One row, driven by its Controller only and minding its own channels only."""

    def test_rows_of_two_devices_with_the_same_quantity_name_do_not_collide(self, registry, qtbot):
        first = registry.attach(DeviceKey(hardware_class=Sensor, controller_id=1), Sensor)
        second = registry.attach(DeviceKey(hardware_class=Sensor, controller_id=2), Sensor)
        for ctrl in (first, second):
            ctrl.thread.ini_hardware()
        row_1, row_2 = make_row(first, 'temperature'), make_row(second, 'temperature')
        requests_2 = []
        second.subscribe_requested.connect(requests_2.append)
        row_1.get_action('temperature_read').trigger()  # each row has its own 'temperature_read'
        qtbot.waitUntil(lambda: row_1.displays['temperature'].text() == '2.5 K', timeout=2000)
        assert requests_2 == []
        assert row_2.displays['temperature'].text() == '-'

    def test_a_row_ignores_another_rows_channels(self, ctrl):
        temperature = make_row(ctrl, 'temperature')
        ctrl.write_failed.emit('gain', 'rejected')
        assert temperature.failed == set()
        assert temperature.led_state() == 'idle'

    def test_a_failure_goes_out_as_a_message_for_the_host(self, ctrl):
        gain = make_row(ctrl, 'gain')
        messages = []
        gain.message.connect(messages.append)
        ctrl.write_failed.emit('gain', 'rejected')
        assert messages == ['error: gain: rejected']
        assert gain.led_state() == 'rejected'

    def test_show_graph_is_the_hosts_to_place(self, ctrl):
        temperature = make_row(ctrl, 'temperature')
        toggled = []
        temperature.show_graph_toggled.connect(lambda channel, shown: toggled.append((channel, shown)))
        temperature.get_action('temperature_show_graph').trigger()
        assert toggled == [('temperature', True)]
        temperature.set_graph_checked('temperature', False)  # the host closed the view itself
        assert toggled == [('temperature', True)]
        assert not temperature.get_action('temperature_show_graph').isChecked()

    def test_a_row_is_disabled_until_its_device_opens(self, registry):
        ctrl = registry.attach(DeviceKey(hardware_class=Sensor, controller_id=3), Sensor)
        row = make_row(ctrl, 'gain')
        value = row.value_widgets['gain']
        assert not value.isEnabled()
        ctrl.thread.ini_hardware()
        assert value.isEnabled()

    def test_the_lock_leaves_what_only_shows(self, ctrl, qtbot):
        temperature = make_row(ctrl, 'temperature')
        gain = make_row(ctrl, 'gain')
        for row in (temperature, gain):
            row.set_locked(True)
        assert not gain.value_widgets['gain'].isEnabled()
        assert not temperature.get_action('temperature_read').isEnabled()
        assert temperature.displays['temperature'].isEnabled()
        assert temperature.get_action('temperature_show_graph').isEnabled()
        gain.set_locked(False)
        assert gain.value_widgets['gain'].isEnabled()

    def test_the_lock_never_prevents_from_stopping(self, registry):
        ctrl = registry.attach(DeviceKey(hardware_class=Mover, controller_id=4), Mover)
        ctrl.thread.ini_hardware()
        position = make_row(ctrl, 'position')
        position.set_locked(True)
        assert not position.value_widgets['position'].isEnabled()
        assert position.get_action('position_stop').isEnabled()

    def test_its_actions_for_the_dock_s_actions_on_all_rows(self, ctrl, qtbot):
        temperature = make_row(ctrl, 'temperature')
        assert temperature.collective_action('snap') is temperature.get_action('temperature_read')
        assert temperature.collective_action('show_graphs') is temperature.get_action('temperature_show_graph')
        assert temperature.collective_action('move_abs') is None

    def test_read_and_grab_share_one_button(self, ctrl, qtbot):
        temperature = make_row(ctrl, 'temperature')
        button = temperature.acquisition_button
        button.set_mode('snap')
        temperature.get_action('temperature_grab').trigger()
        assert button.defaultAction() is temperature.get_action('temperature_grab')  # what is running
        button.click()
        assert not temperature.grabbing
        assert button.defaultAction() is temperature.get_action('temperature_read')

    def test_the_icon_tells_reading_from_setting_and_the_kind(self, qtbot):
        def pixels(*args, **kwargs):
            image = kind_icon(*args, **kwargs).pixmap(20, 20).toImage()
            return tuple(image.pixel(x, y) for x in range(image.width()) for y in range(image.height()))

        icons = {(kind, is_control): pixels(kind, is_control) for kind in Kind for is_control in (False, True)}
        assert len(set(icons.values())) == len(icons)  # all different
        assert pixels(Kind.NUMBER, icon='home') not in icons.values()  # a plugin's own drawing

    def test_every_row_has_the_same_columns(self, ctrl):
        """The ones it does not use are blank"""
        temperature, gain = (QuantityRow(ctrl, ctrl.quantity(name), source=name) for name in ('temperature', 'gain'))
        columns = {'name', 'source', 'connect', 'settings', 'stop', 'acquire', 'value', 'setpoint', 'slider', 'graph'}
        assert set(temperature.alignment) == columns
        assert set(gain.alignment) == columns | {'second_setpoint', 'relative_move'}  # as a DAQ_Move
        temperature.set_module_look(True)  # as a detector's row, which shows no value
        assert set(temperature.alignment) == columns - {'stop', 'value', 'setpoint', 'slider'}
        assert gain.acquisition_button is None and gain.alignment['acquire'].sizeHint().width() == 0

    def test_among_modules_a_measurement_shows_its_value_in_a_tooltip(self, ctrl, qtbot):
        temperature = QuantityRow(ctrl, ctrl.quantity('temperature'), source='sensor / temperature')
        temperature.set_module_look(True)
        assert not temperature.get_action('temperature_display').action.isVisible()
        temperature.get_action('temperature_read').trigger()
        graph = temperature.get_action('temperature_show_graph')
        qtbot.waitUntil(lambda: 'Last value: 2.5 K' in graph.toolTip(), timeout=2000)
        temperature.set_module_look(False)
        assert temperature.get_action('temperature_display').action.isVisible()

    def test_its_source_button_works_while_the_device_is_closed(self, registry, qtbot):
        """It leads to where the row comes from, so it is never disabled"""
        ctrl = registry.attach(DeviceKey(hardware_class=Sensor, controller_id=3), Sensor)
        row = QuantityRow(ctrl, ctrl.quantity('gain'), source='sensor / gain')
        for among_modules in (False, True):
            row.set_module_look(among_modules)
            assert row.get_action('gain_source').action.isVisible() and row.source_button.text() == 'sensor / gain'
        assert row.source_button.isEnabled() and row.caption_label.isEnabled()
        clicked = []
        row.source_clicked.connect(lambda: clicked.append(True))
        row.source_button.click()
        assert clicked == [True]

    def test_without_a_source_its_kind_is_an_icon_only(self, ctrl):
        row = make_row(ctrl, 'gain')
        assert row.source_button is None
        assert row.alignment['source'] is row.get_action('gain_kind').widget
        assert not row.alignment['source'].pixmap().isNull()

    def test_it_shows_a_reading_someone_else_made(self, ctrl, qtbot):
        """Not only its own Read and Grab: another window's read, an extension's step"""
        temperature = make_row(ctrl, 'temperature')
        ctrl.read('temperature', lambda data: None)
        qtbot.waitUntil(lambda: temperature.displays['temperature'].text() == '2.5 K', timeout=2000)

    def test_it_shows_a_step_read(self, ctrl, qtbot):
        temperature = make_row(ctrl, 'temperature')
        ctrl.read_step(['temperature'])
        qtbot.waitUntil(lambda: temperature.displays['temperature'].text() == '2.5 K', timeout=2000)

    def test_its_own_read_shows_once_answered(self, ctrl, qtbot):
        temperature = make_row(ctrl, 'temperature')
        temperature.get_action('temperature_read').trigger()
        assert temperature.led_state() == 'active'
        qtbot.waitUntil(lambda: temperature.displays['temperature'].text() == '2.5 K', timeout=2000)
        assert temperature.led_state() == 'idle'

    def test_a_refused_write_of_a_setting_quantity_shows_its_value_again(self, registry, qtbot):
        """A settings entry the user made a control has no property on the Controller: it is found by name"""
        class Tuned(Sensor):
            params = [{'name': 'exposure', 'type': 'float', 'value': 10.0, 'limits': [1, 100]}]

        ctrl = registry.attach(DeviceKey(hardware_class=Tuned, controller_id=4), Tuned)
        ctrl.thread.ini_hardware()
        qtbot.waitUntil(lambda: ctrl.connected, timeout=2000)
        exposure = ctrl.add_setting_quantity('exposure')
        row = QuantityRow(ctrl, exposure)
        with qtbot.waitSignal(ctrl.settled, timeout=2000):
            row._write('exposure', 20.)
        ctrl.set_bounds('exposure', (1, 50))
        row._write('exposure', 80.)  # refused before it reaches the device
        assert row.sync_for('exposure').value == 20.
        assert row.led_state() == 'rejected'

    def test_a_closed_row_writes_nothing(self, ctrl):
        """Closing disables the row: a value box losing the focus then commits its edit, with nowhere to go"""
        gain = make_row(ctrl, 'gain')
        requests = []
        ctrl.write_requested.connect(lambda name, value: requests.append(name))
        ctrl.thread.close_hardware()
        gain._write('gain', 1.0)  # no RuntimeError from the closed device, inside a Qt slot
        assert requests == [] and gain.pending == set()

    def test_a_detached_row_writes_nothing(self, ctrl):
        gain = make_row(ctrl, 'gain')
        requests = []
        ctrl.write_requested.connect(lambda name, value: requests.append(name))
        gain.detach()
        gain._write('gain', 1.0)
        assert requests == []


class TestQuantityViewer:
    """A viewer subscribed to one quantity: shows what reaches the Controller, triggers nothing."""

    @pytest.fixture
    def viewer(self, ctrl):
        viewer = QuantityViewer(ctrl, ctrl.capabilities.measurements[0])
        shown = []
        viewer.viewer.show_data = shown.append
        return viewer, shown

    def test_it_does_not_listen_until_started(self, viewer, ctrl, qtbot):
        viewer, shown = viewer
        assert not viewer.listening
        ctrl._publish('temperature', 1.0, 0.0)
        qtbot.wait(20)
        assert shown == []

    def test_once_started_it_shows_every_reading_that_reaches_the_controller(self, viewer, ctrl, qtbot):
        viewer, shown = viewer
        viewer.start()
        ctrl.read('temperature', lambda data: None)  # someone else's read: the viewer only listens
        qtbot.waitUntil(lambda: bool(shown), timeout=2000)
        assert shown[0].name == 'temperature' and shown[0].units == 'K'

    def test_starting_triggers_no_acquisition(self, viewer, ctrl, qtbot):
        viewer, shown = viewer
        requests = []
        ctrl.subscribe_requested.connect(requests.append)
        viewer.start()
        qtbot.wait(20)
        assert requests == []

    def test_once_stopped_it_shows_nothing_more(self, viewer, ctrl, qtbot):
        viewer, shown = viewer
        viewer.start()
        viewer.stop()
        assert not viewer.listening
        ctrl._publish('temperature', 1.0, 0.0)
        qtbot.wait(20)
        assert shown == []

    def test_starting_twice_subscribes_once(self, viewer, ctrl):
        viewer, shown = viewer
        viewer.start()
        viewer.start()
        assert len(ctrl._listeners['temperature']) == 1

    def test_a_label_reading_has_no_trace(self, viewer):
        viewer, shown = viewer
        viewer.show_reading('idle')
        assert shown == []
