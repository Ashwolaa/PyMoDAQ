# -*- coding: utf-8 -*-
"""Module-level names that external code imports from these modules."""
import pymodaq_data
import pymodaq_data.data
import pymodaq_data.h5modules.backends
import pymodaq_data.h5modules.exporter


def test_data_reexports_ureg():
    assert pymodaq_data.data.ureg is pymodaq_data.ureg


def test_exporter_reexports_h5backend():
    assert (pymodaq_data.h5modules.exporter.H5Backend
            is pymodaq_data.h5modules.backends.H5Backend)
