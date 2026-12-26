"""A Dashboard that quits is freed, whatever its devices were doing when they were removed"""
from __future__ import annotations

import gc
import time
import weakref

import numpy as np
import pytest
import qt_themes
from qtpy import QtCore

from pymodaq_utils.config import GlobalConfig

import pymodaq.dashboard as dashboard_module
import pymodaq.utils.managers.experiment.experiment_manager as experiment_manager_module
from pymodaq.utils.data import DataActuator, DataToExport
from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import control
from pymodaq.control_modules.devices.device import Device
from pymodaq.dashboard import create_load_dashboard
from pymodaq.utils.managers.experiment.devices import DeviceInfo

config = GlobalConfig()


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


class SlowStage(Device):
    """A stage whose write takes half a second, in its device thread"""
    params: list = []
    x = control(units='mm', lo=-10, hi=10, readback=True, epsilon=0.001)
    position = 0.

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        values = {'x': SlowStage.position, 'x_readback': SlowStage.position}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        time.sleep(0.5)
        SlowStage.position = value


def quit_dashboard(shared_ui) -> None:
    """Quit the Dashboard as its window would"""
    shared_ui.quit_fun()
    shared_ui.mainwindow.close()
    shared_ui.mainwindow.deleteLater()


def collected(qtbot, gone: weakref.ref) -> bool:
    """Once nothing in the test holds it any more: is the object behind *gone* freed?"""
    qtbot.wait(1500)  # ManagerBase.close_subentries_display keeps the manager 1 s after a loading (a timer)
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
    gc.collect()
    return gone() is None


@pytest.fixture
def slow_stage(monkeypatch):
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'slow_stage': SlowStage}[name])


@pytest.mark.parametrize('writing', [False, True], ids=['idle', 'writing'])
def test_a_removed_device_lets_the_dashboard_go(qtbot, tmp_path, monkeypatch, slow_stage, writing):
    """Also when a write is still in its device thread at the removal"""
    qt_themes.set_theme(theme=config('gui', 'style', 'theme')[0], style=config('gui', 'style', 'style')[0])
    monkeypatch.setattr(dashboard_module, 'get_set_layout_path', lambda *args, **kwargs: tmp_path)
    monkeypatch.setattr(experiment_manager_module.ExperimentManager, 'ask_unsaved_loaded',
                        staticmethod(lambda name, action: 'discard'))  # the added device is not saved
    shared_ui, dashboard = create_load_dashboard()
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='slow_stage', controller_id=91,
                                                 do_init=True)])
    qtbot.waitUntil(lambda: stage.initialized, timeout=5000)
    if writing:
        dashboard.modules_manager.write(DataToExport('moves', data=[DataActuator('stage/x', data=4.)]),
                                        lambda positions, failed: None, owner='test')
    dashboard.remove_devices()
    gone = weakref.ref(dashboard)
    quit_dashboard(shared_ui)
    stage = None  # not del: the waitUntil lambda above refers to it
    del dashboard, shared_ui
    assert collected(qtbot, gone)
