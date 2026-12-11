"""The ChannelHub: latest readings, counters, passive reads (next reading after a request), listeners, forgetting"""
from __future__ import annotations

from qtpy.QtCore import QCoreApplication, QEvent, QObject, Signal

from pymodaq_data.data import DataToExport

from pymodaq.utils.managers.modules.channel_hub import ChannelHub


def test_a_reading_becomes_the_latest_and_counts():
    hub = ChannelHub()
    assert hub.latest('stage/x') is None and hub.counter('stage/x') == 0
    hub.publish('stage/x', 1., read_time=10., driver='Scan')
    hub.publish('stage/x', 2., read_time=11.)
    latest = hub.latest('stage/x')
    assert (latest.data, latest.read_time, latest.driver, latest.counter) == (2., 11., None, 2)


def test_a_passive_read_takes_the_first_reading_after_it():
    hub = ChannelHub()
    hub.publish('stage/x', 1., 0.)
    taken = []
    hub.wait_next('stage/x', taken.append)
    hub.publish('stage/x', 2., 1.)
    hub.publish('stage/x', 3., 2.)
    assert [reading.data for reading in taken] == [2.]  # once, the next one


def test_a_passive_read_after_a_given_counter_and_cancelled():
    hub = ChannelHub()
    taken = []
    hub.wait_next('stage/x', taken.append, after=1)
    hub.publish('stage/x', 1., 0.)  # counter 1: not after 1
    cancel = hub.wait_next('stage/x', taken.append)
    cancel()
    hub.publish('stage/x', 2., 1.)
    assert [reading.data for reading in taken] == [2.]


def test_listeners_get_every_reading_until_stopped():
    hub = ChannelHub()
    heard = []
    stop = hub.listen('stage/x', lambda reading: heard.append(reading.data))
    hub.publish('stage/x', 1., 0.)
    hub.publish('stage/x', 2., 1.)
    stop()
    hub.publish('stage/x', 3., 2.)
    assert heard == [1., 2.]


class _Module(QObject):
    title = 'delay'


class _Viewer(QObject):
    title = 'camera'
    grab_done_signal = Signal(DataToExport)


def test_a_destroyed_module_takes_its_source_and_readings_away(qtbot):
    from pymodaq.utils.data import DataActuator

    class Move(_Module):
        move_done_signal = Signal(DataActuator)
        move_failed_signal = Signal(str, str)
        current_value_signal = Signal(DataActuator)

    hub = ChannelHub()
    move = Move()
    source = hub.source(move, actuator=True)
    assert hub.source(move, actuator=True) is source  # shared
    move.current_value_signal.emit(DataActuator('delay', data=1.))
    assert hub.latest('delay').data.value() == 1.
    move.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)  # what the event loop does
    assert hub.latest('delay') is None
    hub.source(_Viewer(), actuator=False)  # a new module: a new source


def test_forget_drops_a_source_and_its_readings():
    hub = ChannelHub()
    viewer = _Viewer()
    source = hub.source(viewer, actuator=False)
    hub.publish('camera', 'a reading', 0.)
    hub.forget(viewer)
    assert hub.latest('camera') is None and hub.source(viewer, actuator=False) is not source
