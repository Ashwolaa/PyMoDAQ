
import pymodaq_scripting.devices as devices


def test_has_devices():
    assert hasattr(devices, 'Actuator')
    assert hasattr(devices, 'Detector')
    assert hasattr(devices, 'Dashboard')

import pytest
from unittest import mock

import pymodaq_scripting.utils as scripting_utils


@pytest.fixture
def actuator_wrapper():
    with mock.patch.object(scripting_utils, "Listener"), \
            mock.patch.object(scripting_utils, "Director"), \
            mock.patch.object(scripting_utils, "sf") as sf_mock, \
            mock.patch.object(scripting_utils.atexit, "register"):
        sf_mock.get_apply_deserializer.return_value = "value"
        yield scripting_utils.LECOActuatorWrapper("dev")


def test_set_move_done_keeps_move_started_in_callback(actuator_wrapper):
    first = actuator_wrapper.move_home()
    started = []
    first.add_done_callback(lambda _f: started.append(actuator_wrapper.move_home()))

    actuator_wrapper.set_move_done(additional_payload=[b""])

    assert first.result() == "value"
    assert len(started) == 1
    assert actuator_wrapper._move_done_future is started[0]
    assert not started[0].done()


def test_send_position_keeps_request_started_in_callback(actuator_wrapper):
    first = actuator_wrapper.get_actuator_value()
    started = []
    first.add_done_callback(lambda _f: started.append(actuator_wrapper.get_actuator_value()))

    actuator_wrapper.send_position(additional_payload=[b""])

    assert first.result() == "value"
    assert len(started) == 1
    assert actuator_wrapper._send_position_future is started[0]
    assert not started[0].done()


def test_callbacks_without_pending_future_are_ignored(actuator_wrapper):
    actuator_wrapper.set_move_done(additional_payload=[b""])
    actuator_wrapper.send_position(additional_payload=[b""])
    assert actuator_wrapper._move_done_future is None
    assert actuator_wrapper._send_position_future is None
