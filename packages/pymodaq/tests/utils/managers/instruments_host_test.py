"""DeviceHost: what a tick and a placement put in the Dashboard (rows, viewers, the device's own dock)"""
from __future__ import annotations

import json

import numpy as np
import pytest
from qtpy import QtWidgets

from pymodaq_gui.utils import DockArea

from pymodaq.control_modules.hardware import discovery
from pymodaq.control_modules.hardware.capabilities import control, measurement
from pymodaq.control_modules.hardware.hardware_registry import HardwareKey, HardwareRegistry
from pymodaq.utils.managers.experiment.devices import DeviceInfo
from pymodaq.utils.managers.instruments.host import DeviceHost
from pymodaq.utils.managers.instruments.model import (
    DeviceInstrument, InstrumentsModel, Placement, Role, group_legacy_modules)


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.array([1.0]) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Stage:
    params = [{'title': 'Speed:', 'name': 'speed', 'type': 'float', 'value': 10.0}]
    enable = control(values=['disabled', 'enabled'], merge_into='x')
    x = control(units='mm', lo=0, hi=10, readback=True, label='X')
    gain = control(lo=0, hi=5, ui_add=('show_graph',))  # no readback: Show Graph plots its own value
    power = measurement(units='W')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        return _Reading(names)

    def write(self, name, value):
        pass


class FakeCommonDocks:
    """Records what goes to the common docks"""

    def __init__(self):
        self.rows: dict[Role, list] = {Role.CONTROL: [], Role.MEASUREMENT: []}
        self.viewers: dict[str, tuple[str, QtWidgets.QWidget]] = {}
        self.shown: dict[str, bool] = {}

    def add_row(self, role, toolbar):
        self.rows[role].append(toolbar)

    def remove_row(self, role, toolbar):
        self.rows[role].remove(toolbar)

    def add_viewer(self, name, title, widget):
        self.viewers[name] = (title, widget)
        self.shown[name] = True

    def remove_viewer(self, name):
        del self.viewers[name]
        self.shown.pop(name, None)

    def show_viewer(self, name, shown):
        self.shown[name] = shown


@pytest.fixture
def registry():
    registry = HardwareRegistry()
    yield registry
    registry.close_all()


@pytest.fixture
def host(registry, qtbot):
    area = DockArea()
    qtbot.addWidget(area)
    model = InstrumentsModel()
    common = FakeCommonDocks()
    host = DeviceHost(model, common, area)
    controller = registry.attach(HardwareKey(hardware_class=Stage, controller_id=0), Stage)
    controller.thread.ini_hardware()
    model.add(DeviceInstrument(controller, 'stage'), in_use={'x', 'x_readback', 'power'})
    yield host, model, common, area
    host.close()


def row_names(common, role):
    return [toolbar.windowTitle() for toolbar in common.rows[role]]


def test_ticked_rows_and_measurements_are_placed_common(host):
    host, model, common, area = host
    assert set(host.rows('stage')) == {'x', 'power'}  # gain is unticked: no row
    assert row_names(common, Role.CONTROL) == ['x']
    assert row_names(common, Role.MEASUREMENT) == ['power']
    assert set(host.viewers('stage')) == {'x_readback', 'power'}
    assert {name: title for name, (title, _) in common.viewers.items()} == {
        'stage/x_readback': 'stage/X readback', 'stage/power': 'stage/power'}
    assert all(viewer.listening for viewer in host.viewers('stage').values())
    assert host.device_dock('stage') is None


def test_unticking_a_viewer_keeps_its_row(host):
    host, model, common, area = host
    model.set_in_use('stage/x_readback', False)
    assert set(host.viewers('stage')) == {'power'}
    assert 'x' in host.rows('stage')  # x itself is still ticked
    assert not host.rows('stage')['x'].get_action('x_readback_show_graph').isChecked()
    model.set_in_use('stage/x', False)  # nothing of the row is ticked any more
    assert 'x' not in host.rows('stage') and row_names(common, Role.CONTROL) == []


def test_a_merged_control_ticked_alone_keeps_its_row(host):
    host, model, common, area = host
    model.set_in_use('stage/x', False)
    model.set_in_use('stage/x_readback', False)
    model.set_in_use('stage/enable', True)
    assert 'x' in host.rows('stage')


def test_show_graph_shows_and_hides_without_unticking(host):
    host, model, common, area = host
    row = host.rows('stage')['power']
    action = row.get_action('power_show_graph')
    assert action.isChecked()
    action.trigger()  # hide
    assert model.is_in_use('stage/power') and 'power' in host.rows('stage')
    assert common.shown['stage/power'] is False and not host.viewers('stage')['power'].listening
    action.trigger()  # show again
    assert common.shown['stage/power'] is True and host.viewers('stage')['power'].listening


def test_show_graph_on_an_unticked_measurement_ticks_it(host):
    host, model, common, area = host
    model.set_in_use('stage/x_readback', False)
    host.rows('stage')['x'].get_action('x_readback_show_graph').trigger()
    assert model.is_in_use('stage/x_readback') and 'x_readback' in host.viewers('stage')


def test_show_graph_of_a_control_without_readback(host):
    host, model, common, area = host
    model.set_in_use('stage/gain', True)
    assert 'gain' not in host.viewers('stage')  # a control's tick is its row, not a viewer
    host.rows('stage')['gain'].get_action('gain_show_graph').trigger()
    assert 'gain' in host.viewers('stage') and not model.is_in_use('stage/gain_readback')


def test_placing_a_device_in_its_own_dock(host):
    host, model, common, area = host
    model.set_device_placement(model.instrument('stage'), Placement.DEVICE)
    dock = host.device_dock('stage')
    assert dock is not None and 'stage' in area.docks
    assert row_names(common, Role.CONTROL) == [] and row_names(common, Role.MEASUREMENT) == []
    assert common.viewers == {}
    device = host.device('stage')
    assert device.rows_layout.count() == 2 and device.viewers_layout.count() == 2
    assert all(viewer.listening for viewer in host.viewers('stage').values())

    model.set_placement('stage/power', Placement.COMMON)  # one row back with the detectors
    assert row_names(common, Role.MEASUREMENT) == ['power'] and set(common.viewers) == {'stage/power'}
    assert host.device_dock('stage') is dock
    model.set_placement('stage/x', Placement.COMMON)  # nothing left in it: the device dock goes
    assert host.device_dock('stage') is None


def test_a_hidden_viewer_stays_hidden_when_moved(host):
    host, model, common, area = host
    host.rows('stage')['power'].get_action('power_show_graph').trigger()  # hide
    model.set_placement('stage/power', Placement.DEVICE)
    viewer = host.viewers('stage')['power']
    assert not viewer.listening and viewer.widget.isHidden()


def test_removing_the_device_removes_everything(host):
    host, model, common, area = host
    model.set_placement('stage/x', Placement.DEVICE)
    model.remove(model.instrument('stage'))
    assert common.rows == {Role.CONTROL: [], Role.MEASUREMENT: []} and common.viewers == {}
    assert 'stage' not in area.docks or not area.docks['stage'].isVisible()


def test_a_device_shows_its_settings_in_the_settings_dock(host, qtbot):
    host, model, common, area = host
    from pymodaq_gui.utils import Dock
    settings_dock = Dock('Settings')
    area.addDock(settings_dock)
    host.settings_dock = settings_dock
    instrument = model.instrument('stage')
    instrument.show_settings(True)
    device = host.device('stage')
    assert device.settings_panel is not None
    assert device.settings_panel.widget in settings_dock.widgets  # attached by default
    assert device.bar.get_action('show_settings').isChecked()
    instrument.show_settings(False)
    assert not instrument.settings_shown and not device.bar.get_action('show_settings').isChecked()


# ── In the Dashboard ─────────────────────────────────────────────────────────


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
                                                 settings_state={'children': {'speed': {'value': 3.0}}},
                                                 in_use={'x', 'x_readback', 'power', 'vanished'})])
    qtbot.waitUntil(lambda: stage.initialized, timeout=3000)
    assert stage.controller.settings['speed'] == 3.0
    assert dashboard.devices == [stage]
    assert dashboard.instruments_model.in_use(stage) == ['stage/power', 'stage/x_readback', 'stage/x']
    assert dashboard.compact_actuator_manager is not None and dashboard.compact_detector_manager is not None
    assert {'stage/power', 'stage/x_readback'} <= set(dashboard.dockarea.docks)

    dashboard.instruments_model.set_device_placement(stage, Placement.DEVICE)
    assert 'stage' in dashboard.dockarea.docks
    assert dashboard.compact_actuator_manager is None  # its only row went to the device dock
    layout = tmp_path / 'with_device.dock'
    dashboard.save_layout_state(layout)
    assert json.loads(layout.read_text())['device_placement'] == {'stage/power': 'device', 'stage/x': 'device', 'stage/gain': 'device'}

    dashboard.instruments_model.set_device_placement(stage, Placement.COMMON)
    dashboard.load_layout_state(layout)
    assert set(dashboard.instruments_model.placements().values()) == {'device'}

    key = HardwareKey(hardware_class=Stage, controller_id=41)
    assert HardwareRegistry.get().ref_count(key) == 1
    dashboard.remove_devices()
    assert dashboard.devices == [] and HardwareRegistry.get().ref_count(key) == 0


def test_a_device_that_cannot_be_loaded_is_skipped(dashboard):
    assert dashboard.load_devices([DeviceInfo(title='nope', device='not_installed')]) == []
    assert dashboard.devices == []


def test_legacy_modules_appear_in_the_panel(dashboard, qtbot):
    dashboard.experiment_manager.execute_entry()  # the default experiment's legacy modules
    qtbot.waitUntil(lambda: dashboard.experiment_manager.entry_applied, timeout=20000)
    titles = {instrument.title for instrument in dashboard.instruments_model.legacy}
    assert titles and titles == {group[0].title for group in
                                 group_legacy_modules(dashboard.modules_manager.modules_all)}
