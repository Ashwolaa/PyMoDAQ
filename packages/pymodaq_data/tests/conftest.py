import atexit
import os
import shutil
import tempfile

# Session-wide isolation of the config folders: importing pymodaq_utils (and the tests building a Config at
# import time) creates and loads config files, and the config singletons save at exit, so PYMODAQ_CONFIG_DIR is
# set before any pymodaq_utils import. The removal is registered first: atexit runs last-in first-out, so it
# runs after the exit-time saves of the configs, which then write into this folder, not the real ~/.pymodaq.
_SESSION_CONFIG_DIR = tempfile.mkdtemp(prefix='pymodaq_data_tests_config_')
os.environ['PYMODAQ_CONFIG_DIR'] = _SESSION_CONFIG_DIR
atexit.register(shutil.rmtree, _SESSION_CONFIG_DIR, ignore_errors=True)

from pymodaq_utils.config import get_set_local_dir  # noqa: E402

get_set_local_dir.cache_clear()  # no path computed before the variable was set may be reused
