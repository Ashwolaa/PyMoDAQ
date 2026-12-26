"""check_plugin on the devices of a plugin: it imports their classes, so it needs pymodaq's Capabilities"""
import sys
import textwrap
from importlib.metadata import EntryPoint

import pytest

from pymodaq_utils.plugin_tools import checks
from pymodaq_utils.plugin_tools.devices import DEVICE_ENTRYPOINT_GROUP

PACKAGE = 'pymodaq_plugins_fakedev'

PYPROJECT = '''[project]
name = "pymodaq_plugins_fakedev"
dynamic = ["version", "urls", "entry-points"]

[urls]
package-url = "https://example.org/fakedev"

[features]
instruments = false
'''

DEVICES_CODE = '''
from pymodaq.devices import Device, control, measurement


class Stage(Device):
    x = control(units='mm', lo=0, hi=10, readback=True)

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names):
        return {}

    def write(self, name, value):
        pass


class Empty(Device):
    pass


class Plain:
    power = measurement(units='W')


class OddUnits(Stage):
    y = measurement(units='vlots')


class MisnamedGet(Stage):
    power = measurement(units='W', get='no_such_method')


class Clash(Stage):
    stop = control(units='mm')  # a Controller method


NOT_A_CLASS = 12
'''


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A plugin repository with a devices module, importable but not installed (no entry points)"""
    package = tmp_path / 'src' / PACKAGE
    package.mkdir(parents=True)
    (package / '__init__.py').write_text('')
    (package / 'devices.py').write_text(textwrap.dedent(DEVICES_CODE))
    (package / 'broken.py').write_text('import a_vendor_sdk_that_is_not_installed\n')
    (package / 'buggy.py').write_text(f'from {PACKAGE}.devices import NoSuchName\n')
    (tmp_path / 'pyproject.toml').write_text(PYPROJECT)
    monkeypatch.syspath_prepend(str(tmp_path / 'src'))
    yield tmp_path
    for module in [m for m in sys.modules if m.split('.')[0] == PACKAGE]:
        del sys.modules[module]


def with_devices(table: str) -> str:
    return PYPROJECT + '\n[tool.pymodaq.devices]\n' + textwrap.dedent(table)


def fake_entrypoints(monkeypatch, devices: dict):
    entrypoints = {DEVICE_ENTRYPOINT_GROUP: [EntryPoint(name, value, DEVICE_ENTRYPOINT_GROUP)
                                             for name, value in devices.items()]}
    monkeypatch.setattr(checks, 'get_entrypoints', lambda group: entrypoints.get(group, []))


def test_check_device_ok(project):
    result = checks.check_device(PACKAGE, 'stage', f'{PACKAGE}.devices:Stage')
    assert (result.item, result.problems, result.warnings) == ('device stage', [], [])


@pytest.mark.parametrize('value, expected', [
    (f'{PACKAGE}.devices:Empty', 'declares no control() or measurement()'),
    (f'{PACKAGE}.devices:Plain', 'derives from pymodaq.devices.Device'),
    (f'{PACKAGE}.devices:MisnamedGet', "get='no_such_method' is not a method of the class"),
    (f'{PACKAGE}.devices:Clash', 'clash with Controller attributes'),
    (f'{PACKAGE}.devices:Missing', 'defines no Missing'),
    (f'{PACKAGE}.devices:NOT_A_CLASS', 'is a int, not a class'),
    (f'{PACKAGE}.buggy:Stage', 'cannot be imported'),  # the plugin's own code is wrong
    ('pymodaq_plugins_other.devices:Stage', 'not in the package')])
def test_check_device_problems(project, value, expected):
    result = checks.check_device(PACKAGE, 'stage', value)
    assert result.warnings == []
    assert len(result.problems) == 1 and expected in result.problems[0], result.problems


def test_units_unknown_to_pint_are_a_finding_not_a_problem(project):
    result = checks.check_device(PACKAGE, 'odd', f'{PACKAGE}.devices:OddUnits')
    assert result.problems == []
    [finding] = result.findings
    assert (finding.code, finding.severity) == ('PMQ340', checks.Severity.WARNING) and 'vlots' in finding.message


def device_results(report):
    return {res.item: res for res in report.results if res.item.startswith('device ')}


def test_check_plugin_package_checks_every_device(project, monkeypatch):
    table = f'''
        stage = "{PACKAGE}.devices:Stage"
        empty = "{PACKAGE}.devices:Empty"
    '''
    (project / 'pyproject.toml').write_text(with_devices(table))
    fake_entrypoints(monkeypatch, {'stage': f'{PACKAGE}.devices:Stage', 'empty': f'{PACKAGE}.devices:Empty'})
    report = checks.check_plugin_package(PACKAGE, project=project)
    results = device_results(report)
    assert set(results) == {'device stage', 'device empty'}
    assert results['device stage'].problems == []
    assert results['device empty'] in report.failures
    assert not [f for res in report.results for f in res.findings if f.code == 'PMQ113']


def test_stale_device_entry_points_are_reported(project, monkeypatch):
    (project / 'pyproject.toml').write_text(with_devices(f'stage = "{PACKAGE}.devices:Stage"'))
    fake_entrypoints(monkeypatch, {'old_name': f'{PACKAGE}.devices:Stage'})  # installed before a rename
    report = checks.check_plugin_package(PACKAGE, project=project)
    stale = [f for res in report.results for f in res.findings if f.code == 'PMQ113']
    assert len(stale) == 1 and 'pip install -e .' in stale[0].hint
    assert set(device_results(report)) == {'device stage'}  # what the next install declares
