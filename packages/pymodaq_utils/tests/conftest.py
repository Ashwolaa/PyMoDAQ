import atexit
import os
import shutil
import tempfile

# Session-wide isolation of the config folders: importing pymodaq_utils already creates and loads config files
# (and the log folder), and the config singletons save at exit, so PYMODAQ_CONFIG_DIR is set before any
# pymodaq_utils import. The removal is registered first: atexit runs last-in first-out, so it runs after the
# exit-time saves of the configs, which then write into this folder instead of the real user/system ones.
_SESSION_CONFIG_DIR = tempfile.mkdtemp(prefix='pymodaq_utils_tests_config_')
os.environ['PYMODAQ_CONFIG_DIR'] = _SESSION_CONFIG_DIR
atexit.register(shutil.rmtree, _SESSION_CONFIG_DIR, ignore_errors=True)

import pytest  # noqa: E402

import pymodaq_utils.config  # noqa: E402
from pymodaq_utils.config import get_set_local_dir  # noqa: E402

get_set_local_dir.cache_clear()  # no path computed before the variable was set may be reused


@pytest.fixture
def isolated_config_dir(tmp_path, monkeypatch):
    """Point the system and user config folders to <tmp_path>/system and <tmp_path>/user (PYMODAQ_CONFIG_DIR)

    Opt-in: tests that read or write config files of the shared real folders use it. The cache of
    get_set_local_dir is cleared before and after so no path leaks from or to other tests.
    """
    config_dir = tmp_path.joinpath('pymodaq_config')
    config_dir.mkdir()
    monkeypatch.setenv('PYMODAQ_CONFIG_DIR', str(config_dir))
    get_set_local_dir.cache_clear()
    yield config_dir
    get_set_local_dir.cache_clear()


@pytest.fixture
def isolated_home(tmp_path, monkeypatch):
    """Point the home folder and the system base folder to temporary ones

    For tests that unset PYMODAQ_CONFIG_DIR to check the default folders: the defaults then resolve inside
    <tmp_path>/home and <tmp_path>/system_base, never in the real ~/.pymodaq or system folder.
    """
    home = tmp_path.joinpath('home')
    home.mkdir()
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('USERPROFILE', str(home))  # Path.home() on Windows
    monkeypatch.setattr(pymodaq_utils.config, 'CONFIG_BASE_PATH', tmp_path.joinpath('system_base'))
    tmp_path.joinpath('system_base').mkdir()
    get_set_local_dir.cache_clear()
    yield home
    get_set_local_dir.cache_clear()
