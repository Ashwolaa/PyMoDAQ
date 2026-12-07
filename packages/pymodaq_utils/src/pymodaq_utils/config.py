import atexit
import datetime
import os
import shutil
import tempfile
import threading
from collections.abc import Iterable

import copy
import functools
from functools import cached_property
from os import environ
import sys
from pathlib import Path
from typing import Optional, Union, Dict, TypeVar, Any, Callable, Type
from typing import Iterable as IterableType

from pymodaq_utils import warnings
from pymodaq_utils.singleton import Singleton
from fasteners import ReaderWriterLock

import toml
import logging


USER = environ.get('USERNAME' if sys.platform == 'win32' else 'USER', 'unknown_user')

CONFIG_BASE_PATH = (
    Path(environ['PROGRAMDATA']) if sys.platform == 'win32' else
    Path('/Library/Application Support') if sys.platform == 'darwin' else
    Path('/etc')
)


KeyType = TypeVar('KeyType')


def replace_item_in_list(items: list[Any],
                         old: Any,
                         new: Any):
    if not isinstance(items, list):
        items = list(items)
    index = items.index(old)
    items[index] = new
    return items


def deep_update(mapping: Dict[KeyType, Any], *updating_mappings: Dict[KeyType, Any]) -> Dict[KeyType, Any]:
    """ Make sure a dictionary is updated using another dict in any nested level
    Taken from Pydantic v1
    """
    updated_mapping = mapping.copy()
    for updating_mapping in updating_mappings:
        for k, v in updating_mapping.items():
            if k in updated_mapping and isinstance(updated_mapping[k], dict) and isinstance(v, dict):
                updated_mapping[k] = deep_update(updated_mapping[k], v)
            else:
                updated_mapping[k] = v
    return updated_mapping


def replace_file_extension(filename: str, ext: str):
    """Replace the extension of a file by the specified one, without the dot"""
    return str(Path(filename).with_suffix('.' + ext.lstrip('.')))


def getitem_recursive(dic, *args, ndepth=0, create_if_missing=False):
    """Will scan recursively a dictionary in order to get the item defined by the iterable args

    Parameters
    ----------
    dic: dict
        the dictionary to scan
    args: an iterable of str
        keys of the dict
    ndepth: int
        by default (0) get the last element defined by args. 1 would mean it get the parent dict, 2 the parent of the
        parent...
    create_if_missing: bool
        if the entry is not present, create it assigning the 'none' default value (as a lower case string)
    Returns
    -------
    object or dict
    """
    args = list(args)
    while len(args) > ndepth:
        try:
            arg = args.pop(0)
            dic = dic[arg]
        except KeyError as e:
            if create_if_missing:
                if len(args) > 0:
                    dic[arg] = {}
                    dic = dic[arg]
                else:
                    dic[arg] = 'none'
                    dic = 'none'
            else:
                raise e
    return dic


def recursive_iterable_flattening(aniterable: IterableType):
    flatten_iter = []
    for elt in aniterable:
        if not isinstance(elt, str) and isinstance(elt, Iterable):
            flatten_iter.extend(recursive_iterable_flattening(elt))
        else:
            flatten_iter.append(elt)
    return flatten_iter


def get_set_path(a_base_path: Path, dir_name: str) -> Path:
    path_to_get = a_base_path.joinpath(dir_name)
    if not path_to_get.is_dir():
        try:
            path_to_get.mkdir(parents=True)
        except PermissionError:
            logging.warning(f"Cannot create local config folder at this location: {path_to_get}"
                            f", try using admin rights. "
                            f"Changing the not permitted path to a user "
                            f"one: {Path.home().joinpath(dir_name)}.")
            path_to_get = Path.home().joinpath(dir_name)
            if not path_to_get.is_dir():
                path_to_get.mkdir(parents=True)
    return path_to_get


@functools.cache
def _get_set_local_dir(user: bool, config_dir_override: Optional[str]) -> Path:
    if config_dir_override:
        return get_set_path(Path(config_dir_override), 'user' if user else 'system')
    if user:
        return get_set_path(Path.home(), '.pymodaq')
    return get_set_path(CONFIG_BASE_PATH, '.pymodaq')


def get_set_local_dir(user=False) -> Path:
    """Defines, creates and returns a local folder where configuration files will be saved

    Depending on the os the configurations files will be stored in CONFIG_BASE_PATH, then
    each user will have another one created that could override the default and system-wide base folder

    If the environment variable ``PYMODAQ_CONFIG_DIR`` is set, the folders are ``<PYMODAQ_CONFIG_DIR>/system``
    and ``<PYMODAQ_CONFIG_DIR>/user`` instead (useful to isolate tests or several installations).

    Parameters
    ----------
    user: bool
        if False get the system-wide folder, otherwise the user folder

    Returns
    -------
    Path: the local path
    """
    return _get_set_local_dir(bool(user), environ.get('PYMODAQ_CONFIG_DIR') or None)


get_set_local_dir.cache_clear = _get_set_local_dir.cache_clear


def get_config_file(config_file_name: str, user=False) -> Path:
    """Get the path of a toml configuration file in the ``config`` folder, creating the folder if needed

    The file itself is neither created nor read. Its extension is replaced by ``.toml``.

    Parameters
    ----------
    config_file_name: str
        The name of the configuration file, with or without extension
    user: bool
        if False use the system-wide config folder, otherwise the user one

    Returns
    -------
    Path
        The path of the toml file

    See Also
    --------
    get_set_config_dir
    """
    return get_set_config_dir('config',user=user).joinpath(replace_file_extension(config_file_name, 'toml'))


def get_set_config_dir(config_name='config', user=False):
    """Creates a folder in the local config directory to store specific configuration files

    Parameters
    ----------
    config_name: (str) name of the configuration folder
    user: bool
        if False get the system-wide folder, otherwise the user folder

    Returns
    -------
    Path

    See Also
    --------
    get_set_local_dir
    """
    return get_set_path(get_set_local_dir(user=user), config_name)


def get_set_log_path():
    """ creates and return the config folder path for log files
    """
    return get_set_config_dir('log')


def create_toml_from_dict(mydict: dict, dest_path: Path):
    """Create a Toml file at a given path from a dictionnary"""
    dest_path.write_text(toml.dumps(mydict))


def check_config(config_base: dict, config_local: dict):
        """Compare two configuration dictionaries. Adding missing keys

        Parameters
        ----------
        config_base: dict
            The base dictionaries with possible new keys
        config_local: dict
            a dict from a local config file potentially missing keys

        Returns
        -------
        bool: True if keys where missing else False
        """
        status = False
        for key in config_base:
            if key in config_local:
                if isinstance(config_base[key], dict):
                    status = status or check_config(config_base[key], config_local[key])
            else:
                config_local[key] = config_base[key]
                status = True
        return status


_BACKUPS_KEPT = 3


def _same_kind(template_value, value) -> bool:
    """True if ``value`` has the type of ``template_value``: ints and floats mix, booleans do not"""
    if isinstance(template_value, bool) or isinstance(value, bool):
        return isinstance(template_value, bool) and isinstance(value, bool)
    if isinstance(template_value, (int, float)) and isinstance(value, (int, float)):
        return True
    return isinstance(value, type(template_value))


def _reconcile_with_template(template: dict, config: dict, add_missing: bool, _path: tuple = (),
                             previous: Optional[dict] = None) -> list:
    """Bring ``config`` (modified in place) in line with ``template`` and return the key paths that were reset

    A value whose type differs from the template one (a list that became a scalar or the reverse, a section
    that became a value or the reverse included) is reset to the template value. Missing keys are added only
    if ``add_missing``. Keys unknown to the template are kept. If ``previous`` (the template that last updated
    ``config``) is given, a value still equal to its previous default (untouched) takes a changed default.
    """
    reset = []
    previous = previous if isinstance(previous, dict) else {}
    for key, template_value in template.items():
        path = _path + (key,)
        if key not in config:
            if add_missing:
                config[key] = copy.deepcopy(template_value)
        elif isinstance(template_value, dict) and isinstance(config[key], dict):
            reset += _reconcile_with_template(template_value, config[key], add_missing, path, previous.get(key))
        elif not _same_kind(template_value, config[key]) or (
                key in previous and config[key] == previous[key] != template_value):
            config[key] = copy.deepcopy(template_value)
            reset.append('/'.join(path))
    return reset


def _backup_config_file(path: Path) -> Path:
    """Copy ``path`` to ``<name>.<stamp>.bak`` next to it, keep only the last ``_BACKUPS_KEPT`` copies"""
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup = path.with_name(f'{path.name}.{stamp}.bak')
    shutil.copy2(path, backup)
    for old_backup in sorted(path.parent.glob(f'{path.name}.*.bak'))[:-_BACKUPS_KEPT]:
        old_backup.unlink(missing_ok=True)
    return backup


def _write_toml_atomically(config: dict, path: Path):
    """Write ``config`` to a temporary file next to ``path`` (same permissions) then replace ``path`` by it"""
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w') as tmp_file:
            tmp_file.write(toml.dumps(config))
        if path.exists():
            shutil.copymode(path, tmp_name)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def copy_template_config(config_file_name: str = 'config', source_path: Optional[Union[Path, str]] = None,
                         dest_path: Optional[Union[Path, str]] = None):
    """Get a toml file path and copy it

    the destination is made of a given folder path (or the system-wide local path by default) and the config_file_name
    appended by the suffix '.toml'

    The source file (or pymodaq config template path by default) is read and dumped in this destination file

    Parameters
    ----------
    config_file_name: str
        the name of the destination config file
    source_path: Path or str
        the path of the toml source to be copied
    dest_path: Path or str
        the destination path of the copied config

    Returns
    -------
    Path: the path of the copied file
    """
    if dest_path is None:
        dest_path = get_set_config_dir('config')
    dest_path = Path(dest_path)

    file_name = Path(config_file_name).stem  # remove eventual extensions
    file_name += '.toml'
    dest_path_with_filename = dest_path.joinpath(file_name)

    if source_path is None:
        config_template_dict = {}
    else:
        config_template_dict = toml.load(Path(source_path))

    create_toml_from_dict(config_template_dict, dest_path_with_filename)
    return dest_path_with_filename


def load_system_config_and_update_from_user(config_file_name: str):
    """load from a system-wide config file, update it from the user config file

    Parameters
    ----------
    config_file_name: str
        The config file to be loaded
    Returns
    -------
    dict: contains the toml system-wide file update with the user file
    """
    config_dict = dict([])
    toml_base_path = get_config_file(config_file_name, user=False)
    if toml_base_path.is_file():
        config_dict = toml.load(toml_base_path)
    toml_user_path = get_config_file(config_file_name, user=True)
    if toml_user_path.is_file():
        config_dict = deep_update(config_dict, toml.load(toml_user_path))
    return config_dict


class ConfigError(Exception):
    """Raised when a configuration cannot be used as expected.

    For instance when a path of keys does not exist (see ``BaseConfig.__call__``) or when a config
    value has the wrong type (e.g. ``debug_level`` in ``pymodaq_utils.logger.set_logger``).
    """


class ConfigSingleton(Singleton):
    _allow_direct_call: bool = False
    def __call__(cls, *args, **kwargs):
        if not cls._allow_direct_call:
            warnings.deprecation_msg(
                "Calling a constructor on Config classes is deprecated.\n"
                "You should use @GlobalConfig.register() decorator instead.\n"
                f"Your config entries will then be stored inside GlobalConfig "
                f"object, prefixed with `config_name` "
                f"(i.e. config['an_entry'] -> config['{getattr(cls, 'config_name', '`self.config_name`')}', 'an_entry'])",
            )
        return Singleton.__call__(cls, *args, **kwargs)



_PYTEST_SEEN = False


def _under_pytest() -> bool:
    """True while a pytest session runs and, once seen, for the rest of the process (atexit saves)

    Called from ``BaseConfig.__init__`` and ``__setitem__`` so the session is recorded before any exit-time save.
    """
    global _PYTEST_SEEN
    if 'PYTEST_CURRENT_TEST' in environ or 'PYTEST_VERSION' in environ:
        _PYTEST_SEEN = True
    return _PYTEST_SEEN


def _write_refused_under_pytest(path: Path) -> bool:
    """True under pytest if ``path`` is not inside the folder given by ``PYMODAQ_CONFIG_DIR`` (or it is unset)"""
    if not _under_pytest():
        return False
    isolated = environ.get('PYMODAQ_CONFIG_DIR')
    try:
        return not (bool(isolated) and Path(path).resolve().is_relative_to(Path(isolated).resolve()))
    except (OSError, ValueError):
        return True


class BaseConfig(metaclass=ConfigSingleton):
    """Base class to manage configuration files

    Should be subclassed with proper class attributes for each configuration file you need with pymodaq

    Attributes
    ----------
    config_name: str
        The name with which the configuration will be saved
    config_template_path: Path
        The Path of the template from which the config is constructed
    config_schema_version: int or None
        Opt-in for plugins, None (default) leaves the config files as they are. An int enables the reconcile on
        load (see ``load``) and the migrations: the version is stored in the template snapshot, never in the toml.
    config_migrations: dict
        ``{v: fn}``, ``fn(config: dict)`` upgrades a file from version ``v`` to ``v + 1`` (in place, or returns
        the new dict). Applied in order to the system and user files, in memory before the backup of the file
        (the copy holds the unmigrated content). A file without stored version (first load after opting in)
        counts as version 0. The version is recorded per file: if a migration
        raises or a file cannot be written, that file keeps its version, so the next start retries it only, while
        a file already migrated is not migrated again. A file whose migration raised is not rewritten by the
        reconcile (reading the system file still lets ``check_config`` add the missing template keys).

    """
    config_template_path: Path = NotImplemented
    config_name: str = NotImplemented
    config_schema_version: Optional[int] = None
    config_migrations: dict = {}
    _reconcile_on_load: bool = False  # True only on the core configs (utils, data, gui, pymodaq), see load

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if '_reconcile_on_load' not in cls.__dict__:
            cls._reconcile_on_load = False  # not inherited: a subclass (e.g. a plugin's) opts in in its own body

    def __init__(self):
        self._lock = ReaderWriterLock()
        self._config = {}
        self._modified_config = {}
        _under_pytest()  # record a pytest session as early as possible
        self.load()
        atexit.register(self.save)

    def __del__(self):
        self.save()

    def __repr__(self):
        return f'{self.config_name} preference file'

    def __call__(self, *args):
        with self._lock.read_lock():
            try:
                ret = getitem_recursive(self._config, *args)
            except KeyError as e:
                raise ConfigError(f'the path {args} does not exist in your configuration toml'
                                  f' file, check your config folder') from e
            return ret

    def __contains__(self, item):
        with self._lock.read_lock():
            ret = self._config.__contains__(item)
        return ret

    def to_dict(self):
        # We need a copy as a returned object will be unlocked
        # So it could be modified
        with self._lock.read_lock():
            ret = copy.deepcopy(self._config)
        return ret

    def to_xml_string(self) -> bytes:
        """ Convert this object to a xml string representing it as a Parameter Tree

        pymodaq_gui is necessary for this purpose
        """
        try:
            from pymodaq_gui.utils.widgets.tree_toml import TreeFromToml
            from pymodaq_gui.parameter.ioxml import parameter_to_xml_string
            config_tree = TreeFromToml(self, capitalize=False)
            return parameter_to_xml_string(config_tree.settings)
        except ImportError:
            return b''

    def get(self, key: Union[str, Iterable[str]], default=None):
        with self._lock.read_lock():
            try:
                ret = self[key]
            except KeyError:
                ret = default
        return ret

    def __getitem__(self, item):
        """for backcompatibility when it was a dictionnary"""
        with self._lock.read_lock():
            if isinstance(item, tuple):
                ret = getitem_recursive(self._config, *item)
            else:
                ret = self._config[item]
        return ret

    def __setitem__(self, key, value):
        _under_pytest()  # record a pytest session: the atexit save must then stay guarded
        with self._lock.write_lock():
            if isinstance(key, tuple):
                # In visible config and modified config
                for config in (self._config, self._modified_config):
                    parent = getitem_recursive(config, *key, ndepth=1, create_if_missing=True)
                    parent[key[-1]] = {} if value is None else value

            else:
                self._config[key] = value
                self._modified_config[key] = value

    def dict_to_add_to_user(self):
        """To subclass"""
        return dict([])

    @cached_property
    def config_path(self):
        """Get the user config path"""
        return get_config_file(self.config_name, user=True)

    @cached_property
    def system_config_path(self):
        """Get the system_wide config path"""
        return get_config_file(self.config_name, user=False)

    def _migrate(self, config: dict, from_version: int) -> list:
        """Apply the migrations from ``from_version`` to ``config_schema_version`` in order, return their names"""
        done = []
        for version in range(from_version, self.config_schema_version):
            migration = self.config_migrations.get(version)
            if migration is not None:
                result = migration(config)
                if isinstance(result, dict) and result is not config:
                    config.clear()
                    config.update(result)
                done.append(f'migration {version}->{version + 1}')
        return done

    def _reconcile_file(self, path: Path, template: dict, add_missing: bool,
                        previous: Optional[dict] = None, from_version: int = 0) -> tuple:
        """Reconcile one existing config file with the template, rewriting it only if it changed

        The migrations run first, in memory; if the file then changed and a value was reset or a migration ran, it
        is backed up (unmigrated content) before it is rewritten. Returns the text for the load warning (None if
        the file did not change, or changed without a reset or a migration) and whether the file is up to date:
        False if a migration raised (the
        warning then names the file and the error, the file is not touched) or if it could not be written.
        The warning lists the reset keys and the migrations applied."""
        config = toml.load(path)
        original = copy.deepcopy(config)
        reset = []
        if self.config_schema_version is not None:
            try:
                reset = self._migrate(config, from_version)
            except Exception as e:  # the file stays as it is, the migration is retried at the next start
                return f'{path} not migrated ({type(e).__name__}: {e})', False
        reset += _reconcile_with_template(template, config, add_missing, previous=previous)
        if config == original:
            return None, True
        try:
            backup = _backup_config_file(path) if reset else None
            _write_toml_atomically(config, path)
        except OSError as e:  # e.g. read-only system file: keep loading, as without reconcile
            return (f'{path} could not be updated ({e}), reset by hand: {", ".join(reset)}' if reset else None,
                    False)
        return f'{path} (copy kept in {backup}): {", ".join(reset)}' if reset else None, True

    def _reconcile_files(self, system_path: Path, user_path: Path):
        """Reconcile the existing system and user files with the template before they are read

        Missing keys are added to the system file only (the user file holds overrides). Untouched system values
        (equal to the default of the template snapshot ``config/.template_snapshots/<name>.toml``) take a changed
        default; the snapshot is (re)written only when the template changed and the system file is up to date, or
        when ``config_schema_version`` rises (the version of each file is then recorded, see ``config_migrations``).
        A single warning lists the reset keys and the migrations of both files. Under pytest nothing is done
        (one warning) unless both files are inside the folder given by ``PYMODAQ_CONFIG_DIR``, as for ``save``."""
        refused = [str(path) for path in (system_path, user_path) if _write_refused_under_pytest(path)]
        if refused:
            logging.getLogger(__name__).warning(
                f'Not reconciling config {self.config_name} with its template under pytest: set '
                f'PYMODAQ_CONFIG_DIR to an isolated folder containing {", ".join(refused)}')
            return
        template = toml.load(self.config_template_path) if self.config_template_path is not None else {}
        snapshot_path = system_path.parent.joinpath('.template_snapshots', system_path.name)
        try:
            snapshot = toml.load(snapshot_path) if snapshot_path.is_file() else {}
        except (OSError, toml.TomlDecodeError):
            snapshot = {}
        previous, stored_version = snapshot.get('template'), snapshot.get('schema_version', 0)
        stored_files = snapshot.get('file_versions', {})  # per file, only when the two files differ
        files = {system_path: (True, previous)}
        if user_path.resolve() != system_path.resolve():  # one file when the system folder fell back to home
            files[user_path] = (False, None)  # user values are explicit overrides: never "untouched"
        roles = {system_path: 'system', user_path: 'user'}
        results = {path: self._reconcile_file(path, template, add_missing, prev,
                                              stored_files.get(roles[path], stored_version))
                   for path, (add_missing, prev) in files.items() if path.is_file()}
        messages = [message for message, _ in results.values() if message]
        if messages:
            logging.getLogger(__name__).warning(
                f'The {self.config_name} config did not match its template and was updated: ' + '; '.join(messages))
        version = self.config_schema_version
        system_ok = results.get(system_path, (None, True))[1]
        if version is None:
            new_snapshot = dict(template=template) if previous != template and system_ok else None
        else:  # each file keeps its own version: a file that failed is retried, one that succeeded is not rerun
            all_ok = all(ok for _, ok in results.values())  # a file not there yet is created at the current version
            reached = {}
            for path in files:
                kept = stored_files.get(roles[path], stored_version)
                reached[roles[path]] = version if (results[path][1] if path in results else all_ok) else kept
            new_snapshot = dict(template=template if system_ok else previous, schema_version=min(reached.values()))
            if new_snapshot['template'] is None:
                del new_snapshot['template']
            if len(set(reached.values())) > 1:
                new_snapshot['file_versions'] = reached
            progress = (system_ok and previous != template) or any(
                reached[roles[path]] != stored_files.get(roles[path], stored_version) for path in files)
            if new_snapshot == snapshot or not progress:  # nothing new to record: a failed start writes nothing
                new_snapshot = None
        if new_snapshot is not None:
            try:
                snapshot_path.parent.mkdir(exist_ok=True)
                _write_toml_atomically(new_snapshot, snapshot_path)
            except OSError as e:
                logging.getLogger(__name__).info(f'Template snapshot {snapshot_path} not written: {e}')

    def load(self):
        """Load a configuration file from both system-wide and user file
        check also if missing entries in the configuration file compared to the template

        If ``_reconcile_on_load`` is True (core configs) or ``config_schema_version`` is set (plugin opt-in),
        both files are first reconciled with the template:
        a value whose type differs from the template one (a list that became a scalar included) is reset to the
        template default after a ``<file>.<stamp>.bak`` copy (last 3 kept), missing keys are added to the system
        file, untouched system values follow a changed template default, ``config_migrations`` run (in memory,
        before the backup of the file), each changed file is replaced atomically and one warning lists the reset
        keys and migrations.
        See ``_reconcile_files``."""

        # write lock because it MODIFIES config
        with self._lock.write_lock():
            toml_system_path = get_config_file(self.config_name, user=False)
            toml_user_path = get_config_file(self.config_name, user=True)
            if self._reconcile_on_load or self.config_schema_version is not None:
                self._reconcile_files(toml_system_path, toml_user_path)
            if toml_system_path.is_file():
                config = toml.load(toml_system_path)
                if self.config_template_path is not None:
                    config_template = toml.load(self.config_template_path)
                else:
                    config_template = {}
                if check_config(config_template, config):  # check if all fields from template are there
                    # (could have been  modified by some commits)
                    create_toml_from_dict(config, toml_system_path)

            else:
                copy_template_config(self.config_name, self.config_template_path, toml_system_path.parent)

            if not toml_user_path.is_file():
                # create the author from environment variable
                config_dict = self.dict_to_add_to_user()
                if config_dict is not None:
                    create_toml_from_dict(config_dict, toml_user_path)
            self._config = load_system_config_and_update_from_user(self.config_name)
            self._modified_config = toml.load(get_config_file(self.config_name, user=True))

    def save(self):
        """Save the current Config object into the user toml file and reload it

        A pytest session is detected from ``PYTEST_CURRENT_TEST`` or ``PYTEST_VERSION`` and remembered once seen
        (at config creation, at ``__setitem__`` or here), so the atexit save is covered even if no ``save()`` ran
        during a test. Under pytest the file is written only if ``config_path`` is inside the folder given by
        ``PYMODAQ_CONFIG_DIR``; otherwise a warning is logged and nothing is written.
        """
        if _write_refused_under_pytest(self.config_path):
            logging.warning(f'Not saving config {self.config_name} under pytest: set PYMODAQ_CONFIG_DIR to '
                            f'an isolated folder containing its file to allow it')
            return
        with self._lock.write_lock():
            self.config_path.write_text(toml.dumps(self._modified_config))
            #  self._config = self.load_config(self.config_name, self.config_template_path)

    def get_children(self, *path: IterableType[str]):
        """ Get the list of config entries at a given path within the configuration toml file

        new in 4.3.0
        """
        with self._lock.read_lock():
            ret = list(getitem_recursive(self._config, *path).keys())
        return ret

class CacheConfig(BaseConfig):
    _allow_direct_call: bool = True

class GlobalConfig(metaclass=Singleton):
    """Singleton registry of the configurations (``BaseConfig`` instances), indexed by name

    Config classes are added with the ``register`` decorator. The key of an entry is the ``config_name`` of the
    class, cut after its last ``config_`` if it contains one. A value is read with ``GlobalConfig()('name', 'section',
    'entry')`` or ``GlobalConfig()['name', 'section', 'entry']``: the first key is the registered name, the other
    ones are forwarded to that configuration. An empty key returns all the configurations as a dict.
    """
    config_name: str = 'global'
    _register_lock: threading.Lock = threading.Lock()

    def __init__(self):
        self._configs = {}

    @classmethod
    def register(cls) -> Callable:
        """ To be used as a decorator

        Register in the config registry a new config class using its name
        """
        def inner_wrapper(wrapped_class: Type[BaseConfig]) -> Callable:
            #TODO: Check for config file compatibility here.
            if wrapped_class.config_template_path is NotImplemented or \
                    wrapped_class.config_name is NotImplemented:
                raise NotImplementedError(f'{wrapped_class} does not properly provide a valid value for '
                                          f'`config_template_path` ({wrapped_class.config_template_path}) or for '
                                          f'`config_name` ({wrapped_class.config_name})')
            config = cls()
            name = wrapped_class.config_name
            if 'config_' in name:
                name = name.split('config_')[-1]

            with cls._register_lock:
                if name in config._configs:
                    raise ValueError(f'Failed to register {wrapped_class.__name__}. Config {name} already registered for {config._configs[name].__class__.__name__}')

                wrapped_class._allow_direct_call = True
                config.add_config(name, wrapped_class())
                wrapped_class._allow_direct_call = False
            return wrapped_class

        return inner_wrapper

    def add_config(self, name : str, config : BaseConfig):
        self._configs[name] = config

    @cached_property
    def config_path(self):
        """Get the user config path"""
        return get_set_config_dir(user=True)

    @cached_property
    def system_config_path(self):
        """Get the system_wide config path"""
        return get_set_config_dir(user=False)

    def __str__(self):
        return ('Managing configurations for:\n'
            + '\n'.join(map(
                lambda kv: f'\t{kv[0]}: {kv[1]}',
                self._configs.items(),
            ))
        )
    def __contains__(self, item):
        return item in self._configs

    def get(self, key: Union[str, Iterable[str]], default=None):
        try:
            ret = self[key]
        except KeyError:
            ret = default
        return ret

    def __call__(self, *args):
        return self[args]

    def __getitem__(self, key):
        config = self._configs
        if key == ():
            return self.to_dict()

        if isinstance(key, tuple):
            config = config[key[0]]
            key = key[1:]
        return config[key]

    def __setitem__(self, key, value):
        config = self._configs
        if isinstance(key, tuple):
            config = config[key[0]]
            key = key[1:]
        config[key] = value

    def to_dict(self):
        return {name : config.to_dict() for name, config in self._configs.items()}

    def save(self):
        for config in self._configs.values():
            config.save()

@GlobalConfig.register()
class Config(BaseConfig):
    """Main class to deal with configuration values for PyMoDAQ"""
    config_template_path = Path(__file__).parent.joinpath('resources/config_template.toml')
    config_name = 'utils'
    _reconcile_on_load = True


    def dict_to_add_to_user(self):
        """To subclass"""
        return dict(user=dict(name=USER))

    def __call__(self, *args):
        """Get the value at the key path ``args``, accepting singular or plural spelling of some keys

        The path is forwarded to ``BaseConfig.__call__``, which raises ``ConfigError`` if it does not exist.
        If the path contains ``backend``, ``debug_level`` or ``dynamic`` and the value found is not a list, the
        plural spelling (``backends``, ``debug_levels``, ``dynamics``) is tried and returned if it exists,
        otherwise the scalar is returned wrapped in a list. A list found under the singular key is returned
        as is. A path containing the plural spelling is forwarded unchanged: its value is returned, and a
        missing plural key raises ``ConfigError`` (there is no fallback to the singular key).
        ``hdf5_backend`` is looked up the same way as the other singular keys but is not renamed, so its value
        is returned as found (a scalar is not wrapped in a list). Any other path is forwarded unchanged.

        Parameters
        ----------
        *args: Any
            The keys (section names then entry name) leading to the wanted value

        Returns
        -------
        Any
            The value stored in the configuration at this path
        """
        if 'backend' in args:
            entry = super().__call__(*args)
            if not isinstance(entry, list):
                try:
                    args = replace_item_in_list(args, 'backend', 'backends')
                    return super().__call__(*args)
                except (ConfigError, KeyError):
                    return [entry]
            else:
                return entry
        elif 'debug_level' in args:
            entry = super().__call__(*args)
            if not isinstance(entry, list):
                args = replace_item_in_list(args, 'debug_level', 'debug_levels')
                try:
                    return super().__call__(*args)
                except (KeyError, ConfigError):
                    return [entry]
            else:
                return entry
        elif 'dynamic' in args:
            entry = super().__call__(*args)
            if not isinstance(entry, list):
                args = replace_item_in_list(args, 'dynamic', 'dynamics')
                try:
                    return super().__call__(*args)
                except (KeyError, ConfigError):
                    return [entry]
            else:
                return entry
        elif 'hdf5_backend' in args:
            entry = super().__call__(*args)
            if not isinstance(entry, list):
                try:
                    return super().__call__(*args)
                except (KeyError, ConfigError):
                    return [entry]                                

        return super().__call__(*args)


def _delete_config_files(config : BaseConfig):
    """
    **DO NOT USE IN PRODUCTION**

    Delete config files stored on the disk, leaving the config object
    in an **undetermined state**.

    Parameters
    ----------
    config : BaseConfig
        The config object whose files are to be deleted

    Returns
    -------

    """
    get_config_file(config.config_name, user=False).unlink(missing_ok=True)
    get_config_file(config.config_name, user=True).unlink(missing_ok=True)
