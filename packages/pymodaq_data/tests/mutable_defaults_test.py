import numpy as np
import pytest

from pymodaq_data import data as data_mod


@pytest.mark.parametrize('cls', [data_mod.DataWithAxes, data_mod.DataRaw,
                                 data_mod.DataCalculated, data_mod.DataFromRoi])
def test_axes_default_not_shared(cls):
    extra = {'source': 'raw'} if cls is data_mod.DataWithAxes else {}
    dwa1 = cls('d1', data=[np.arange(3.)], **extra)
    dwa1._axes.append(data_mod.Axis('x', data=np.arange(3.)))
    dwa2 = cls('d2', data=[np.arange(3.)], **extra)
    assert all(ax.label != 'x' for ax in dwa2._axes)


def test_data_to_export_default_not_shared():
    dte1 = data_mod.DataToExport('a')
    dte1.append(data_mod.DataRaw('d', data=[np.arange(3.)]))
    dte2 = data_mod.DataToExport('b')
    assert len(dte2) == 0


def test_data_to_export_non_list_raises():
    with pytest.raises(TypeError):
        data_mod.DataToExport('a', data=())
