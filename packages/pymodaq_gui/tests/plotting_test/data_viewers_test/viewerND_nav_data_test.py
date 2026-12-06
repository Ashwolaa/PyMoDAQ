import logging
from unittest import mock

import numpy as np
import pytest

from pymodaq_data.data import DataRaw, Axis, DataSource
from pymodaq_gui.plotting.data_viewers import viewerND
from pymodaq_gui.plotting.data_viewers.viewerND import UniformDataDisplayer, SpreadDataDisplayer


def make_data():
    axes = [Axis('nav', data=np.arange(5.), index=0), Axis('sig', data=np.arange(10.), index=1)]
    return DataRaw('data', data=[np.random.rand(5, 10)], nav_indexes=(0,), axes=axes)


@pytest.mark.parametrize('klass', [UniformDataDisplayer, SpreadDataDisplayer])
def test_get_nav_data_processor_failure_returns_none_and_warns(qtbot, caplog, klass):
    displayer = klass(*[mock.MagicMock() for _ in range(6)])
    displayer._filter_type = 'mean'
    displayer._processor = mock.MagicMock()
    displayer._processor.get.return_value.process.side_effect = RuntimeError('boom')

    with caplog.at_level(logging.WARNING, logger=viewerND.logger.name):
        res = displayer.get_nav_data(make_data(), 1, 5)

    assert displayer._processor.get.return_value.process.called
    assert res is None
    assert 'Could not compute the mathematical function' in caplog.text
