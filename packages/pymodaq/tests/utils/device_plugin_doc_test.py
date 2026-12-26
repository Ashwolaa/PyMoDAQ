"""The code of the page 'Device plugins' is written to a package, checked and run."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pymodaq.control_modules.devices.data_device import DataDevice
from pymodaq.control_modules.devices.declaration_check import declaration_problems, declaration_warnings
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry

PAGE = Path(__file__).parents[4] / 'docs' / 'src' / 'developer_folder' / 'device_plugins.rst'
BLOCK_RE = re.compile(r'\.\. code-block:: python\n   :caption: (?P<path>\S+)\n\n(?P<code>(?:   .*\n|\n)+)')
PYMEASURE_RE = re.compile(r'\.\. code-block:: python\n\n(?P<code>(?:   .*\n|\n)+)')


def dedented(code: str) -> str:
    return re.sub(r'^   ', '', code, flags=re.M).rstrip() + '\n'


@pytest.fixture
def written_package(tmp_path):
    if not PAGE.is_file():
        pytest.skip('docs not available (installed package)')
    blocks = {m['path']: dedented(m['code']) for m in BLOCK_RE.finditer(PAGE.read_text(encoding='utf-8'))}
    assert len(blocks) == 3, sorted(blocks)
    for path, code in blocks.items():
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(code, encoding='utf-8')
    for folder in ('.', 'hardware', 'devices'):
        (tmp_path / 'pymodaq_plugins_acme' / folder / '__init__.py').touch()
    return tmp_path


@pytest.fixture
def oven_class(written_package, monkeypatch):
    monkeypatch.syspath_prepend(str(written_package))
    from pymodaq_plugins_acme.devices.oven import Oven
    yield Oven
    for module in [name for name in sys.modules if name.split('.')[0] == 'pymodaq_plugins_acme']:
        del sys.modules[module]


def test_the_test_of_the_page_passes(written_package):
    env = {**os.environ, 'QT_QPA_PLATFORM': 'offscreen',
           'PYTHONPATH': os.pathsep.join([str(written_package), os.environ.get('PYTHONPATH', '')])}
    result = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
                             str(written_package / 'tests' / 'test_oven.py')],
                            cwd=written_package, env=env, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_device_does_what_the_page_says(oven_class, qtbot):
    registry = DeviceRegistry()
    controller = registry.attach(DeviceKey(oven_class, 1), oven_class)
    try:
        controller.settings['port'] = 'COM9'
        messages = []
        controller.device_status.connect(lambda connected, info: messages.append(info))
        controller.open_device()
        qtbot.waitUntil(lambda: controller.open_failed, timeout=5000)
        assert messages == ['no oven on COM9']

        controller.settings['port'] = 'COM1'
        controller.open_device()
        qtbot.waitUntil(lambda: controller.connected, timeout=5000)
        with pytest.raises(ValueError):
            controller.write('setpoint', 600.)
        controller.write('heater', 'on')
        device, done, failed = DataDevice(controller, 'oven'), [], []
        device.write('setpoint', 303., done.append, failed.append)
        qtbot.waitUntil(lambda: bool(done or failed), timeout=10000)
        assert not failed and done[0].value() == pytest.approx(303., abs=0.5)  # it waited for the temperature
        device.write('setpoint', 400., done.append, failed.append)
        qtbot.wait(300)
        with qtbot.waitSignal(controller.action_done, timeout=5000):
            controller.run_action('setpoint', 'stop')
        got = []
        device.read_step(['temperature', 'power'], lambda data, missing: got.append((data, missing)))
        qtbot.waitUntil(lambda: bool(got), timeout=5000)
        data, missing = got[0]
        assert not missing and data['temperature'].value() < 390. and data['power'].value() == 5.
        device.dispose()
    finally:
        registry.close_all()


def test_the_pymeasure_device_of_the_page_is_sound():
    pytest.importorskip('pymeasure')
    if not PAGE.is_file():
        pytest.skip('docs not available (installed package)')
    [match] = PYMEASURE_RE.finditer(PAGE.read_text(encoding='utf-8'))
    namespace = {}
    exec(dedented(match['code']), namespace)
    device = namespace['TemperatureController']
    assert declaration_problems(device) == [] and declaration_warnings(device) == []
    assert device.heater.values
