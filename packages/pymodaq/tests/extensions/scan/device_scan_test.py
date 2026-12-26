"""The first slice of the Dashboard <-> Capabilities integration: a 1D scan over a device's control while a legacy
detector records, end to end (Dashboard, DAQ_Scan, ModulesManager channels, HDF5 file)"""
from __future__ import annotations

import time

import numpy as np
import pytest

from pymodaq.control_modules.enums import DAQTypesEnum
from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device import Device
from pymodaq.extensions.scan.daq_scan import DAQScan
from pymodaq.utils.managers.experiment.devices import DeviceInfo
from pymodaq.utils.plugin_testing import loaded_extension


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


TRANSMISSIONS = {'open': 1., 'red': 0.5, 'blue': 0.25}


class ScanStage(Device):
    """x settles at once on its readback; power reads 10 * x; a filter wheel (discrete) sets the transmission"""
    params: list = []
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.01)
    filter = control(values=list(TRANSMISSIONS))
    power = measurement(units='W')
    transmission = measurement()

    def open(self, settings):
        self._x = 0.
        self._filter = 'open'

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        values = {'x': self._x, 'x_readback': self._x, 'power': 10 * self._x, 'filter': self._filter,
                  'transmission': TRANSMISSIONS[self._filter]}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        if name == 'x':
            self._x = value
        else:
            self._filter = value


@pytest.fixture
def scan_with_a_device(monkeypatch, qtbot):
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'scan_stage': ScanStage}[name])
    with loaded_extension(DAQScan) as (dashboard, scan):
        [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='scan_stage', controller_id=61,
                                                     do_init=True)])
        qtbot.waitUntil(lambda: stage.initialized, timeout=5000)
        viewer = dashboard.add_det('camera', DAQTypesEnum.DAQ0D, 'Mock')  # the legacy mock plugin
        viewer.init_hardware_ui(True)
        qtbot.waitUntil(lambda: viewer.initialized_state, timeout=10000)
        dashboard.modules_manager.add_modules([viewer])  # as the module loader does: the extensions get it too
        monkeypatch.setattr(scan, 'show_file_attributes', lambda *args: True)  # no metadata dialog
        yield dashboard, scan, viewer
        dashboard.remove_devices()


def test_a_1d_scan_over_a_device_control_while_a_legacy_detector_records(scan_with_a_device, qtbot):
    dashboard, scan, viewer = scan_with_a_device
    manager = scan.modules_manager
    assert 'stage/x' in manager.actuators_name and 'stage/power' in manager.detectors_name

    manager.selected_actuators_name = ['stage/x']
    manager.selected_detectors_name = [viewer.title, 'stage/power']
    scan.scanner.set_scan_type_and_subtypes('Scan1D', 'Linear')
    for name, value in (('start', 0.), ('stop', 2.), ('step', 1.)):
        scan.scanner.scanner.settings.child(name).setValue(value)

    # done once its data are saved: is_running turns False at the stop, before the last point is written
    with qtbot.waitSignal(scan.scan_acquisition.workers_terminated, timeout=30000):
        scan.start_scan()

    assert dashboard.devices[0].controller.owner_of('x') is None  # released at the end of the run
    saver = scan.module_and_data_saver
    assert set(saver.detectors) >= {'stage', viewer.title}  # one group per device, one per legacy detector
    h5saver = scan.h5saver
    titles = {node.attrs['TITLE'] for node in h5saver.walk_nodes('/') if 'TITLE' in node.attrs}
    assert 'stage' in titles and viewer.title in titles
    power = next(node for node in h5saver.walk_nodes('/')
                 if node.attrs['TITLE'] == 'power' and 'Data' in node.name)
    np.testing.assert_allclose(np.asarray(power.read()).ravel(), [0., 10., 20.])


def test_a_scan_over_a_discrete_control_steps_its_values_by_index(scan_with_a_device, qtbot):
    dashboard, scan, _viewer = scan_with_a_device
    manager = scan.modules_manager
    manager.selected_actuators_name = ['stage/filter']
    manager.selected_detectors_name = ['stage/transmission']
    scan.scanner.set_scan_type_and_subtypes('Scan1D', 'Linear')
    for name, value in (('start', 0.), ('stop', 2.), ('step', 1.)):
        scan.scanner.scanner.settings.child(name).setValue(value)

    # done once its data are saved: is_running turns False at the stop, before the last point is written
    with qtbot.waitSignal(scan.scan_acquisition.workers_terminated, timeout=30000):
        scan.start_scan()

    h5saver = scan.h5saver
    transmission = next(node for node in h5saver.walk_nodes('/')
                        if node.attrs['TITLE'] == 'transmission' and 'Data' in node.name)
    np.testing.assert_allclose(np.asarray(transmission.read()).ravel(), [1., 0.5, 0.25])
    axis = next(node for node in h5saver.walk_nodes('/')
                if node.attrs['TITLE'] == 'stage/filter' and 'Axis' in node.name)
    assert list(axis.attrs['discrete_values']) == ['open', 'red', 'blue']
    np.testing.assert_allclose(np.asarray(axis.read()).ravel(), [0., 1., 2.])



def test_taking_over_a_scanned_control_from_the_panel_stops_the_scan(scan_with_a_device, qtbot, monkeypatch):
    dashboard, scan, _viewer = scan_with_a_device
    read = ScanStage.read

    def slow_read(self, *args, **kwargs):  # the run lasts long enough to be taken over
        time.sleep(0.02)
        return read(self, *args, **kwargs)
    monkeypatch.setattr(ScanStage, 'read', slow_read)
    manager = scan.modules_manager
    manager.selected_actuators_name = ['stage/x']
    manager.selected_detectors_name = ['stage/power']
    scan.scanner.set_scan_type_and_subtypes('Scan1D', 'Linear')
    for name, value in (('start', 0.), ('stop', 10.), ('step', 0.05)):
        scan.scanner.scanner.settings.child(name).setValue(value)

    scan.start_scan()
    qtbot.waitUntil(lambda: scan.scan_acquisition.is_running, timeout=5000)
    controller = dashboard.devices[0].controller
    qtbot.waitUntil(lambda: controller.owner_of('x') == 'DAQ_Scan', timeout=5000)
    panel = dashboard.instruments_panel
    row = panel.item_param('stage/x')
    assert row.opts['context']['take_over:x'] == 'Take over X from DAQ_Scan'
    panel.confirm_take_over = lambda label, role, owner: True
    assert scan.scan_acquisition.is_running
    row.contextMenu('take_over:x')

    qtbot.waitUntil(lambda: not scan.scan_acquisition.is_running, timeout=10000)
    assert controller.owner_of('x') is None  # free for the row's own toolbar
    assert 'take_over:x' not in row.opts['context']
