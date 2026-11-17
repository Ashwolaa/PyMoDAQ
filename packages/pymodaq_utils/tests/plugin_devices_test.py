"""The [tool.pymodaq.devices] table: its format, the build hook writing the entry points, check_plugin on devices"""
import sys
import textwrap
from importlib.metadata import EntryPoint

import pytest

from pymodaq_utils.plugin_tools import checks
from pymodaq_utils.plugin_tools.devices import DEVICE_ENTRYPOINT_GROUP, declared_devices, entry_problems
from pymodaq_utils.resources.hatch_build_plugins import update_metadata_from_toml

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
from pymodaq.control_modules.hardware.capabilities import control, measurement


class Stage:
    x = control(units='mm', lo=0, hi=10, readback=True)

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        return None


class Empty:
    pass


class MisnamedGet:
    power = measurement(units='W', get='no_such_method')


class Clash:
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


# the table


def test_declared_devices():
    assert declared_devices({}) == {}
    assert declared_devices({'tool': {'pymodaq': {'classifiers': []}}}) == {}
    assert declared_devices({'tool': {'pymodaq': {'devices': {'a': 'p.m:A'}}}}) == {'a': 'p.m:A'}


@pytest.mark.parametrize('name, value, package', [
    ('stage', 'pymodaq_plugins_x.devices:Stage', None),
    ('fake_stage-2', 'pymodaq_plugins_x.devices.stage:FakeStage', 'pymodaq_plugins_x'),
    ('_stage', 'pymodaq_plugins_x:Stage', 'pymodaq_plugins_x')])
def test_entry_ok(name, value, package):
    assert entry_problems(name, value, package) == []


@pytest.mark.parametrize('name, value, package, expected', [
    ('stage/x', 'p.m:Stage', None, 'device name'),  # '/' separates device and quantity in the keys
    ('2stage', 'p.m:Stage', None, 'device name'),
    ('stage', 'p.m.Stage', None, 'module.path:ClassName'),
    ('stage', 'p.m:Stage.inner', None, 'module.path:ClassName'),
    ('stage', 'p.m:', None, 'module.path:ClassName'),
    ('stage', 12, None, 'module.path:ClassName'),
    ('stage', 'other_package.m:Stage', 'pymodaq_plugins_x', 'not in the package')])
def test_entry_problems(name, value, package, expected):
    problems = entry_problems(name, value, package)
    assert len(problems) == 1 and expected in problems[0]


# the build hook


def test_hook_writes_the_device_entry_points(tmp_path):
    (tmp_path / 'pyproject.toml').write_text(with_devices(f'''
        stage = "{PACKAGE}.devices:Stage"
        other = "{PACKAGE}.devices.more:Other"
    '''))
    metadata = {'name': PACKAGE}
    update_metadata_from_toml(metadata, tmp_path)
    assert metadata['entry-points'][DEVICE_ENTRYPOINT_GROUP] == {'stage': f'{PACKAGE}.devices:Stage',
                                                                'other': f'{PACKAGE}.devices.more:Other'}
    assert metadata['entry-points']['pymodaq.plugins'] == {'fakedev': PACKAGE}  # unchanged


def test_hook_without_devices_writes_no_device_group(tmp_path):
    (tmp_path / 'pyproject.toml').write_text(PYPROJECT)
    metadata = {'name': PACKAGE}
    update_metadata_from_toml(metadata, tmp_path)
    assert DEVICE_ENTRYPOINT_GROUP not in metadata['entry-points']


def test_hook_refuses_a_malformed_table(tmp_path):
    (tmp_path / 'pyproject.toml').write_text(with_devices('''
        stage = "pymodaq_plugins_other.devices:Stage"
    '''))
    with pytest.raises(ValueError, match=r'\[tool.pymodaq.devices\].*not in the package'):
        update_metadata_from_toml({'name': PACKAGE}, tmp_path)


# check_plugin


def test_check_device_ok(project):
    result = checks.check_device(PACKAGE, 'stage', f'{PACKAGE}.devices:Stage')
    assert (result.item, result.problems, result.warnings) == ('device stage', [], [])


@pytest.mark.parametrize('value, expected', [
    (f'{PACKAGE}.devices:Empty', 'declares no control() or measurement()'),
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


def test_a_missing_vendor_module_is_a_warning(project):
    result = checks.check_device(PACKAGE, 'stage', f'{PACKAGE}.broken:Stage')
    assert result.problems == []
    assert 'a_vendor_sdk_that_is_not_installed' in result.warnings[0]


def test_find_devices_reads_the_pyproject_first(project, monkeypatch):
    fake_entrypoints(monkeypatch, {'installed': f'{PACKAGE}.devices:Stage',
                                   'not_mine': 'pymodaq_plugins_other.devices:Stage'})
    assert checks.find_devices(PACKAGE) == {'installed': f'{PACKAGE}.devices:Stage'}
    (project / 'pyproject.toml').write_text(with_devices(f'stage = "{PACKAGE}.devices:Stage"'))
    assert checks.find_devices(PACKAGE, project) == {'stage': f'{PACKAGE}.devices:Stage'}


def test_a_package_with_devices_only_is_installed(monkeypatch):
    fake_entrypoints(monkeypatch, {'stage': f'{PACKAGE}.devices:Stage'})
    assert checks.is_installed(PACKAGE)
    assert not checks.is_installed('pymodaq_plugins_other')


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
