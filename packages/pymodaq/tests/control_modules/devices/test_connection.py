"""Connection settings: the params of a device marked ``'connection': True``, kept in the experiment"""
from pymodaq_gui.parameter import Parameter

from pymodaq.control_modules.devices.connection import (connection_params, connection_paths, connection_settings,
                                                        connection_state, is_connection)

PARAMS = [
    {'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
    {'title': 'Gain:', 'name': 'gain', 'type': 'int', 'value': 1},
    {'title': 'Network:', 'name': 'network', 'type': 'group', 'children': [
        {'title': 'Host:', 'name': 'host', 'type': 'str', 'value': 'localhost', 'connection': True},
        {'title': 'Timeout:', 'name': 'timeout', 'type': 'float', 'value': 1.0},
    ]},
    {'title': 'Display:', 'name': 'display', 'type': 'group', 'children': [
        {'title': 'Colour:', 'name': 'colour', 'type': 'str', 'value': 'red'},
    ]},
]


def test_the_connection_params_keep_their_groups():
    kept = connection_params(PARAMS)
    assert [param['name'] for param in kept] == ['port', 'network']
    assert [child['name'] for child in kept[1]['children']] == ['host']
    assert [child['name'] for child in PARAMS[2]['children']] == ['host', 'timeout']  # the class's own untouched


def test_the_paths_of_the_connection_params():
    assert connection_paths(PARAMS) == [('port',), ('network', 'host')]
    assert connection_paths([{'name': 'gain', 'type': 'int', 'value': 1}]) == []


def test_a_settings_state_reduced_to_the_connection_settings():
    settings = Parameter.create(name='settings', type='group', children=PARAMS)
    settings.child('port').setValue('COM3')
    settings.child('gain').setValue(5)
    settings.child('network', 'host').setValue('lab-pc')
    state = connection_state(PARAMS, {'children': settings.saveState(filter='user')['children']})

    fresh = Parameter.create(name='settings', type='group', children=PARAMS)
    fresh.restoreState(state, addChildren=False, removeChildren=False)
    assert (fresh['port'], fresh['gain'], fresh['network', 'host']) == ('COM3', 1, 'lab-pc')
    assert connection_state(PARAMS, None) is None


def test_a_live_parameter_tells_if_it_is_a_connection_setting():
    settings = Parameter.create(name='settings', type='group', children=PARAMS)
    assert is_connection(settings.child('port')) and is_connection(settings.child('network', 'host'))
    assert not is_connection(settings.child('gain')) and not is_connection(settings.child('network'))


def test_the_connection_settings_of_a_live_tree():
    settings = Parameter.create(name='settings', type='group', children=PARAMS)
    assert [(path, param.value()) for path, param in connection_settings(settings)] == [
        (('port',), 'COM1'), (('network', 'host'), 'localhost')]
