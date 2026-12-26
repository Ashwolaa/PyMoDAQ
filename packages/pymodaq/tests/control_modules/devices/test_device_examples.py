"""The example devices, which plugin authors copy, are sound"""
import inspect
import runpy
from pathlib import Path

import pytest

from pymodaq.control_modules.devices.capabilities import declared_quantities
from pymodaq.control_modules.devices.declaration_check import declaration_problems, declaration_warnings

EXAMPLES = sorted((Path(__file__).parents[3] / 'examples').glob('device_window_*example.py'))


def test_the_examples_are_found():
    assert len(EXAMPLES) == 4


@pytest.mark.parametrize('path', EXAMPLES, ids=lambda path: path.stem)
def test_an_example_device_passes_its_checks(path):
    namespace = runpy.run_path(str(path), run_name='example')
    devices = [obj for obj in namespace.values()
               if inspect.isclass(obj) and obj.__module__ == 'example' and declared_quantities(obj)]
    assert devices
    for device in devices:
        assert declaration_problems(device) == [] and declaration_warnings(device) == []
