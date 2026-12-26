"""The DataMixer mixes a Dashboard's device measurements as it mixes legacy detectors (D2, design §7): it snaps them
itself (a one-shot read, as DataMixer), and, once its model is initialized, mixes whatever readings they get from
whoever acquires them (passive: it only listens, it never claims)"""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq_data import DataSource, DataToExport, DataWithAxes

from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device import Device
from pymodaq.extensions.data_mixer.data_mixer import DataMixer
from pymodaq.utils.managers.experiment.devices import DeviceInfo
from pymodaq.utils.plugin_testing import loaded_extension


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


class Stage(Device):
    """power reads 10 * x; every read is counted"""
    params: list = []
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.01)
    power = measurement(units='W')

    def open(self, settings):
        self._x = 2.

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        values = {'x': self._x, 'x_readback': self._x, 'power': 10 * self._x}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        self._x = value


class Recorder:
    """A model keeping what the DataMixer gives it"""
    def __init__(self):
        self.mixed: list[DataToExport] = []

    def process_dte(self, dte: DataToExport) -> DataToExport:
        self.mixed.append(dte)
        return DataToExport('computed')

    def names(self, index: int = -1) -> set[str]:
        return {dwa.name for dwa in self.mixed[index]}


@pytest.fixture
def mixer_with_a_device(monkeypatch, qtbot):
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'mix_stage': Stage}[name])
    with loaded_extension(DataMixer) as (dashboard, mixer):
        [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='mix_stage', controller_id=63,
                                                     do_init=True)])
        qtbot.waitUntil(lambda: stage.initialized, timeout=5000)
        mixer.model_class = Recorder()
        yield dashboard, mixer, mixer.model_class
        dashboard.remove_devices()


def test_a_snap_reads_the_selected_device_measurements(mixer_with_a_device, qtbot):
    _dashboard, mixer, model = mixer_with_a_device
    assert 'stage/power' in mixer.modules_manager.detectors_name
    mixer.modules_manager.selected_detectors_name = ['stage/power', 'stage/x_readback']

    mixer.snap()

    qtbot.waitUntil(lambda: len(model.mixed) == 1, timeout=5000)
    assert model.names() == {'power', 'x_readback'}
    qtbot.wait(100)
    assert len(model.mixed) == 1  # mixed once, not again by its own readings


def test_once_initialized_it_mixes_the_readings_someone_else_acquires(mixer_with_a_device, qtbot):
    dashboard, mixer, model = mixer_with_a_device
    controller = dashboard.devices[0].controller
    mixer.modules_manager.selected_detectors_name = ['stage/power', 'stage/x_readback']
    mixer.ini_model()

    controller.poll('power', 20)  # the rows' Grab
    qtbot.wait(200)
    assert model.mixed == []  # x_readback has no reading yet: nothing to mix
    controller.poll('x_readback', 20)

    qtbot.waitUntil(lambda: len(model.mixed) >= 3, timeout=5000)
    assert all({dwa.name for dwa in dte} == {'power', 'x_readback'} for dte in model.mixed)
    assert controller.owner_of('power') is None  # passive: nothing claimed
    controller.stop_poll('power')
    controller.stop_poll('x_readback')


def test_a_deselected_measurement_is_no_longer_mixed(mixer_with_a_device, qtbot):
    dashboard, mixer, model = mixer_with_a_device
    controller = dashboard.devices[0].controller
    mixer.modules_manager.selected_detectors_name = ['stage/power', 'stage/x_readback']
    mixer.ini_model()
    mixer.modules_manager.selected_detectors_name = ['stage/power']

    controller.poll('power', 20)
    qtbot.waitUntil(lambda: len(model.mixed) >= 2, timeout=5000)
    controller.stop_poll('power')

    assert all({dwa.name for dwa in dte} == {'power'} for dte in model.mixed)


def test_a_legacy_detector_and_a_device_are_mixed_together(mixer_with_a_device, qtbot):
    from pymodaq.control_modules.enums import DAQTypesEnum
    dashboard, mixer, model = mixer_with_a_device
    controller = dashboard.devices[0].controller
    viewer = dashboard.add_det('camera', DAQTypesEnum.DAQ0D, 'Mock')
    viewer.init_hardware_ui(True)
    qtbot.waitUntil(lambda: viewer.initialized_state, timeout=10000)
    mixer.modules_manager.add_modules([viewer])
    mixer.modules_manager.selected_detectors_name = ['camera', 'stage/power']

    mixer.snap()
    qtbot.waitUntil(lambda: len(model.mixed) == 1, timeout=5000)
    origins = {dwa.origin for dwa in model.mixed[0]}
    assert origins == {'camera', 'stage'}

    mixer.ini_model()
    viewer.grab()
    controller.poll('power', 20)
    qtbot.waitUntil(lambda: len(model.mixed) >= 3, timeout=10000)
    viewer.stop()
    controller.stop_poll('power')
    qtbot.waitUntil(lambda: not viewer.grab_state, timeout=5000)
    assert all({dwa.origin for dwa in dte} == {'camera', 'stage'} for dte in model.mixed[1:])
    # removed here: left to the teardown, its thread outlives the app (an existing DataMixer + legacy viewer issue)
    dashboard.remove_modules([viewer])


class Summing(Recorder):
    def process_dte(self, dte: DataToExport) -> DataToExport:
        super().process_dte(dte)
        total = sum(float(dwa.value()) for dwa in dte)
        return DataToExport('computed', data=[DataWithAxes('total', source=DataSource.calculated,
                                                           data=[np.array([total])])])


def test_a_scan_records_the_mixer_and_the_device_measurement_it_mixes(monkeypatch, qtbot):
    """The DataMixer triggers the device measurement it mixes, the scan records it passively: the scan leaves it
    unclaimed (claimed, the DataMixer's read would wait for the scan, which waits for the DataMixer)"""
    from pymodaq.extensions.scan.daq_scan import DAQScan
    from pymodaq.utils.gui_utils.loader_utils import create_extension
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'mix_stage': Stage}[name])
    with loaded_extension(DAQScan) as (dashboard, scan):
        [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='mix_stage', controller_id=64,
                                                     do_init=True)])
        qtbot.waitUntil(lambda: stage.initialized, timeout=5000)
        win, mixer = create_extension(dashboard, DataMixer, show_extension=False)
        try:
            mixer.model_class = Summing()
            mixer.modules_manager.selected_detectors_name = ['stage/power']
            mixer.create_computed_detectors()
            qtbot.waitUntil(lambda: 'DataMixer' in dashboard.modules_manager.detectors_name, timeout=10000)
            computed = dashboard.modules_manager.get_mod_from_name('DataMixer', 'det')
            qtbot.waitUntil(lambda: computed.initialized_state, timeout=10000)
            monkeypatch.setattr(scan, 'show_file_attributes', lambda *args: True)
            manager = scan.modules_manager
            manager.selected_actuators_name = ['stage/x']
            manager.selected_detectors_name = ['DataMixer', 'stage/power']
            scan.scanner.set_scan_type_and_subtypes('Scan1D', 'Linear')
            for name, value in (('start', 0.), ('stop', 2.), ('step', 1.)):
                scan.scanner.scanner.settings.child(name).setValue(value)

            # done once its data are saved: is_running turns False at the stop, before the last point is written
            with qtbot.waitSignal(scan.scan_acquisition.workers_terminated, timeout=30000):
                scan.start_scan()

            totals = [float(dwa.value()) for dte in mixer.model_class.mixed for dwa in dte]
            assert totals == [0., 10., 20.]
            power = next(node for node in scan.h5saver.walk_nodes('/')
                         if node.attrs['TITLE'] == 'power' and 'Data' in node.name)
            np.testing.assert_allclose(np.asarray(power.read()).ravel(), [0., 10., 20.])
        finally:
            mixer.quit_fun()
            win.mainwindow.close()
            dashboard.remove_devices()
