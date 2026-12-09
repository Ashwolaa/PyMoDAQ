import importlib
import sys
import types
from unittest import mock

import numpy as np

from pymodaq_data import data as data_mod
from pymodaq_data.h5modules.exporter import ExporterFactory


class _Signal:
    instances = []

    def __init__(self, data, original_metadata=None, axes=None):
        self.data = data
        self.axes = axes
        self.saved = None
        _Signal.instances.append(self)

    def save(self, filename):
        self.saved = filename


def _load_module():
    hs = types.ModuleType('hyperspy.api_nogui')
    hs.signals = types.SimpleNamespace(Signal1D=_Signal, Signal2D=_Signal, BaseSignal=_Signal)
    pkg = types.ModuleType('hyperspy')
    pkg.api_nogui = hs
    with mock.patch.dict(sys.modules, {'hyperspy': pkg, 'hyperspy.api_nogui': hs}):
        mod = importlib.import_module('pymodaq_data.h5modules.exporters.hyperspy')
        return importlib.reload(mod)


def test_exporter_registers_and_exports():
    mod = _load_module()
    assert hasattr(mod, 'H5hspyExporter'), 'module swallowed an exception while importing'
    assert 'hspy' in ExporterFactory.exporters_registry
    assert ExporterFactory.exporters_registry['hspy']['Hyperspy file format'] is mod.H5hspyExporter

    axes = [data_mod.Axis('x', 'm', data=np.linspace(0, 1, 5), index=0)]
    dwa = data_mod.DataRaw('raw', data=[np.arange(5.)], axes=axes)
    node = mock.MagicMock()
    node.attrs = {'data_type': 'data1D', 'distribution': 'uniform'}
    with mock.patch.object(mod, 'DataLoader') as loader:
        loader.return_value.load_data.return_value = dwa
        mod.H5hspyExporter().export_data(node, 'out.hspy')

    sig = _Signal.instances[-1]
    assert isinstance(sig.data, np.ndarray)
    np.testing.assert_array_equal(sig.data, np.arange(5.))
    assert sig.saved == 'out.hspy'
    assert sig.axes[0]['name'] == 'x'
    assert sig.axes[0]['_type'] == 'UniformDataAxis'


def test_build_axis_small_steps():
    mod = _load_module()
    exporter = mod.H5hspyExporter()
    nonuniform = np.array([0, 1e-12, 3e-12, 10e-12])
    ax = exporter.build_hyperspy_axis(nonuniform, 0, 'x', 's', False)
    assert ax['_type'] == 'DataAxis'
    uniform = np.arange(5) * 1e-12
    ax = exporter.build_hyperspy_axis(uniform, 0, 'x', 's', False)
    assert ax['_type'] == 'UniformDataAxis'
