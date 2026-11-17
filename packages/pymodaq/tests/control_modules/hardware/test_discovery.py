"""Discovery of the Capabilities devices through the pymodaq.devices entry points"""
import logging
import sys
import textwrap
from importlib.metadata import EntryPoint

import pytest

from pymodaq.control_modules.hardware import discovery
from pymodaq.control_modules.hardware.capabilities import Capabilities
from pymodaq.utils import daq_utils

GROUP = 'pymodaq.devices'
PACKAGE = 'pymodaq_plugins_discovered'

DEVICES_CODE = '''
from pymodaq.control_modules.hardware.capabilities import control


class Stage:
    x = control(units='mm')


NOT_A_CLASS = 12
'''


@pytest.fixture
def entrypoints(tmp_path, monkeypatch):
    """Fake pymodaq.devices entry points (fill the returned list) and an importable package"""
    package = tmp_path / PACKAGE
    package.mkdir()
    (package / '__init__.py').write_text('')
    (package / 'devices.py').write_text(textwrap.dedent(DEVICES_CODE))
    monkeypatch.syspath_prepend(str(tmp_path))
    found = []
    monkeypatch.setattr(discovery, 'get_entrypoints', lambda group: list(found) if group == GROUP else [])
    discovery.get_device_entries.cache_clear()
    yield found
    discovery.get_device_entries.cache_clear()
    for module in [m for m in sys.modules if m.split('.')[0] == PACKAGE]:
        del sys.modules[module]


def entry(name, value):
    return EntryPoint(name, value, GROUP)


def test_names_are_listed_without_importing(entrypoints):
    entrypoints.extend([entry('stage', f'{PACKAGE}.devices:Stage'),
                        entry('absent', f'{PACKAGE}.not_written_yet:Absent')])
    assert discovery.get_device_names() == ['absent', 'stage']
    assert f'{PACKAGE}.devices' not in sys.modules
    stage = discovery.get_device_entries()['stage']
    assert (stage.module, stage.class_name, stage.package) == (f'{PACKAGE}.devices', 'Stage', PACKAGE)


def test_a_malformed_entry_is_skipped(entrypoints, caplog):
    entrypoints.extend([entry('stage', f'{PACKAGE}.devices.Stage'), entry('a/b', f'{PACKAGE}.devices:Stage')])
    with caplog.at_level(logging.WARNING):
        assert discovery.get_device_names() == []
    assert caplog.text.count('ignored') == 2


def test_a_name_declared_twice_keeps_the_first(entrypoints, caplog):
    entrypoints.extend([entry('stage', f'{PACKAGE}.devices:Stage'), entry('stage', 'pymodaq_plugins_other.m:Stage'),
                        entry('stage', f'{PACKAGE}.devices:Stage')])  # same package seen twice: no warning
    with caplog.at_level(logging.WARNING):
        assert discovery.get_device_entries()['stage'].value == f'{PACKAGE}.devices:Stage'
    assert caplog.text.count('the first one is used') == 1


def test_load_device_class(entrypoints):
    entrypoints.append(entry('stage', f'{PACKAGE}.devices:Stage'))
    klass = discovery.load_device_class('stage')
    assert klass.__name__ == 'Stage'
    assert [q.name for q in Capabilities.from_device(klass).controls] == ['x']


@pytest.mark.parametrize('value, error, match', [
    (f'{PACKAGE}.devices:Missing', ImportError, 'defines no Missing'),
    (f'{PACKAGE}.not_written_yet:Absent', ImportError, 'not_written_yet'),
    (f'{PACKAGE}.devices:NOT_A_CLASS', TypeError, 'not a class')])
def test_load_device_class_errors(entrypoints, value, error, match):
    entrypoints.append(entry('stage', value))
    with pytest.raises(error, match=match):
        discovery.load_device_class('stage')


def test_load_an_unknown_device(entrypoints):
    entrypoints.append(entry('stage', f'{PACKAGE}.devices:Stage'))
    with pytest.raises(KeyError, match=r"known devices: \['stage'\]"):
        discovery.load_device_class('other')


def test_a_package_with_devices_only_registers_its_config(monkeypatch):
    found = {GROUP: [entry('stage', 'pymodaq_plugins_devonly.devices.stage:Stage')]}
    monkeypatch.setattr(daq_utils, 'get_entrypoints', lambda group: found.get(group, []))
    assert daq_utils.get_plugin_packages() == ['pymodaq_plugins_devonly']
