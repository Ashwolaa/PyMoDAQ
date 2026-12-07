"""Reconcile on load (part 1): retyped keys and lists that became scalars reset to the template default, missing
keys added, backups, one warning, atomic write. Every test runs in a temporary PYMODAQ_CONFIG_DIR."""
import atexit
import logging
import sys

import pytest
import toml

import pymodaq_utils.config
from pymodaq_utils.config import BaseConfig, CacheConfig, Config, GlobalConfig, get_config_file

TEMPLATE = dict(general=dict(level=1, name='new', choices=['a', 'b'], mode='fast', ratio=0.5, flag=True),
                section=dict(entry=2))


def make_config(template, name='schema', reconcile=True, version=None, migrations=None):
    """A fresh test-only config (new class, so a new singleton) reading ``template``"""
    class SchemaConfig(BaseConfig):
        _allow_direct_call = True
        _reconcile_on_load = reconcile
        config_schema_version = version
        config_migrations = migrations or {}
        config_template_path = template
        config_name = name
    config = SchemaConfig()
    atexit.unregister(config.save)
    return config


@pytest.fixture
def files(isolated_config_dir, tmp_path):
    """template path, system file, user file (the files themselves are written by each test)"""
    template = tmp_path.joinpath('template.toml')
    template.write_text(toml.dumps(TEMPLATE))
    return template, get_config_file('schema', user=False), get_config_file('schema', user=True)


def backups(path):
    return sorted(path.parent.glob(f'{path.name}.*.bak'))


def write(path, content: dict):
    path.write_text(toml.dumps(content))


def test_switch_only_on_core_configs():
    assert BaseConfig._reconcile_on_load is False
    assert CacheConfig._reconcile_on_load is False
    assert Config._reconcile_on_load is True


def test_switch_not_inherited_by_subclasses_but_kept_when_set_in_own_body(files):
    """a plugin-style subclass of a core Config does not inherit the switch; a subclass setting it keeps it"""
    class PluginConfig(Config):
        config_name = 'plugin'

    class OptInConfig(Config):
        _reconcile_on_load = True

    assert PluginConfig._reconcile_on_load is False
    assert OptInConfig._reconcile_on_load is True
    assert Config._reconcile_on_load is True

    template, system, user = files
    write(system, dict(general=dict(level='high')))

    class PluginSchemaConfig(Config):
        _allow_direct_call = True
        config_template_path = template
        config_name = 'schema'
    config = PluginSchemaConfig()
    atexit.unregister(config.save)
    assert config('general', 'level') == 'high'  # not reconciled: the retyped value is untouched
    assert backups(system) == []



def test_retyped_and_list_to_scalar_reset_others_kept(files, caplog):
    template, system, user = files
    old = dict(general=dict(level='high', name='mine', choices='a', mode=['slow', 'fast'], ratio=2, flag=True),
               section=3, unknown=dict(kept=1))
    write(system, old)
    with caplog.at_level(logging.WARNING):
        config = make_config(template)
    general = config('general')
    assert general['level'] == 1  # str -> template int
    assert general['choices'] == ['a', 'b']  # scalar where the template has a list
    assert general['mode'] == 'fast'  # list where the template has a scalar: default, not the first element
    assert config('section') == dict(entry=2)  # value where the template has a section
    assert general['name'] == 'mine' and general['ratio'] == 2 and config('unknown', 'kept') == 1
    assert toml.load(system)['general']['mode'] == 'fast'
    [backup] = backups(system)
    assert toml.load(backup) == old
    messages = [r.getMessage() for r in caplog.records if 'did not match its template' in r.getMessage()]
    assert len(messages) == 1
    for key in ('general/level', 'general/choices', 'general/mode', 'section'):
        assert key in messages[0]
    assert 'general/ratio' not in messages[0]  # an int where the template has a float is no retype


def test_missing_keys_added_to_system_file_only(files):
    template, system, user = files
    write(system, dict(general=dict(level=3)))
    write(user, dict(general=dict(name='me')))
    config = make_config(template)
    assert toml.load(system)['general']['flag'] is True
    assert toml.load(system)['section'] == dict(entry=2)
    assert toml.load(user) == dict(general=dict(name='me'))
    assert config('general', 'level') == 3 and config('general', 'name') == 'me'
    assert backups(system) == [] and backups(user) == []  # nothing was reset


def test_file_without_drift_neither_rewritten_nor_backed_up(files):
    template, system, user = files
    write(system, TEMPLATE)
    write(user, dict(general=dict(name='me')))
    stamps = {path: path.stat().st_mtime_ns for path in (system, user)}
    make_config(template)
    assert {path: path.stat().st_mtime_ns for path in (system, user)} == stamps
    assert backups(system) == [] and backups(user) == []


def test_user_file_reconciled_and_backed_up(files):
    template, system, user = files
    write(system, TEMPLATE)
    write(user, dict(general=dict(level='high', choices='a', name='me')))
    system_mtime = system.stat().st_mtime_ns
    config = make_config(template)
    assert toml.load(user) == dict(general=dict(level=1, choices=['a', 'b'], name='me'))
    assert config('general', 'level') == 1 and config('general', 'name') == 'me'
    assert len(backups(user)) == 1 and backups(system) == []
    assert system.stat().st_mtime_ns == system_mtime
    config.save()  # what the exit-time save writes: the reconciled values, not the stale ones
    assert toml.load(user)['general']['level'] == 1


def test_only_last_three_backups_kept(files):
    template, system, user = files
    for level in range(5):
        write(system, dict(general=dict(level=f'retyped {level}')))
        make_config(template)
    kept = backups(system)
    assert len(kept) == 3
    assert [toml.load(path)['general']['level'] for path in kept] == ['retyped 2', 'retyped 3', 'retyped 4']


@pytest.mark.skipif(sys.platform == 'win32', reason='POSIX permissions')
def test_atomic_write_keeps_permissions_and_leaves_no_temp_file(files):
    template, system, user = files
    write(system, dict(general=dict(level='high')))
    system.chmod(0o644)
    make_config(template)
    assert system.stat().st_mode & 0o777 == 0o644
    assert sorted(path.name for path in system.parent.iterdir() if path.name.endswith('.tmp')) == []


def test_off_by_default_keeps_retyped_value(files):
    template, system, user = files
    write(system, dict(general=dict(level='high')))
    config = make_config(template, reconcile=False)
    assert config('general', 'level') == 'high'
    assert config('section', 'entry') == 2  # missing keys are still added, as before
    assert backups(system) == []


def test_single_file_when_system_and_user_folders_coincide(files, monkeypatch):
    template, system, user = files
    monkeypatch.setattr(pymodaq_utils.config, 'get_set_local_dir', lambda user=False: system.parent.parent)
    write(system, dict(general=dict(level='high')))
    config = make_config(template)
    assert config('general', 'level') == 1 and config('section', 'entry') == 2
    assert len(backups(system)) == 1


def test_unwritable_file_warns_and_loads(files, monkeypatch, caplog):
    template, system, user = files
    write(system, dict(general=dict(level='high')))

    def refuse(path):
        raise PermissionError('read-only')
    monkeypatch.setattr(pymodaq_utils.config, '_backup_config_file', refuse)
    with caplog.at_level(logging.WARNING):
        config = make_config(template)
    assert config('general', 'level') == 'high'
    assert 'could not be updated' in caplog.text and 'general/level' in caplog.text


def test_scalar_debug_level_back_to_template_through_global_config(isolated_config_dir):
    """Acceptance: a reconciled retyped key read through GlobalConfig.__getitem__ is the template value"""
    template = Config.config_template_path
    name = 'schema_utils'
    write(get_config_file(name, user=False), dict(general=dict(debug_level='DEBUG')))
    config = make_config(template, name=name)
    expected = toml.load(template)['general']['debug_level']
    GlobalConfig().add_config(name, config)
    try:
        assert GlobalConfig()[name, 'general', 'debug_level'] == expected
        assert GlobalConfig()(name, 'general', 'debug_level') == expected
    finally:
        GlobalConfig()._configs.pop(name)


# Reconcile on load (part 2): pytest guard, template snapshot, untouched keys follow a new default

OLD_TEMPLATE = dict(general=dict(TEMPLATE['general'], name='old', ratio=0.25), section=dict(entry=2))


def snapshot_of(system):
    return system.parent.joinpath('.template_snapshots', system.name)


@pytest.mark.parametrize('config_dir', ['elsewhere', None])
def test_no_reconcile_write_outside_pymodaq_config_dir_under_pytest(files, tmp_path, monkeypatch, caplog,
                                                                    config_dir):
    """Under pytest a file outside PYMODAQ_CONFIG_DIR (or with it unset) is neither backed up nor rewritten"""
    template, system, user = files
    folders = {False: system.parent.parent, True: user.parent.parent}
    monkeypatch.setattr(pymodaq_utils.config, 'get_set_local_dir', lambda user=False: folders[bool(user)])
    if config_dir is None:
        monkeypatch.delenv('PYMODAQ_CONFIG_DIR')
    else:
        monkeypatch.setenv('PYMODAQ_CONFIG_DIR', str(tmp_path.joinpath(config_dir)))
    write(system, dict(TEMPLATE, general=dict(TEMPLATE['general'], level='high')))
    write(user, dict(general=dict(choices='a')))
    contents = {path: path.read_bytes() for path in (system, user)}
    with caplog.at_level(logging.WARNING):
        config = make_config(template)
    assert {path: path.read_bytes() for path in (system, user)} == contents
    assert backups(system) == [] and backups(user) == [] and not snapshot_of(system).parent.exists()
    assert config('general', 'level') == 'high'  # skipped, not reconciled in memory
    assert 'Not reconciling config schema' in caplog.text


def test_first_snapshot_written_without_changing_defaults(files):
    template, system, user = files
    write(system, OLD_TEMPLATE)
    config = make_config(template)
    assert config('general', 'name') == 'old' and backups(system) == []
    assert toml.load(snapshot_of(system)) == dict(template=TEMPLATE)


def test_snapshot_written_when_system_file_created(files):
    template, system, user = files
    make_config(template)
    assert toml.load(snapshot_of(system)) == dict(template=TEMPLATE)


def test_untouched_keys_take_new_default_changed_ones_kept(files, caplog):
    template, system, user = files
    snapshot_of(system).parent.mkdir()
    write(snapshot_of(system), dict(template=OLD_TEMPLATE))
    old = dict(OLD_TEMPLATE, general=dict(OLD_TEMPLATE['general'], ratio=0.75))
    write(system, old)
    write(user, dict(general=dict(choices=['a'])))
    with caplog.at_level(logging.WARNING):
        config = make_config(template)
    assert toml.load(system)['general']['name'] == 'new'  # untouched: follows the new default
    assert config('general', 'ratio') == 0.75  # changed by the user: kept
    assert toml.load(user) == dict(general=dict(choices=['a']))  # user overrides are never "untouched"
    [backup] = backups(system)
    assert toml.load(backup) == old
    assert 'general/name' in caplog.text and 'general/ratio' not in caplog.text
    assert toml.load(snapshot_of(system)) == dict(template=TEMPLATE)


def test_snapshot_rewritten_only_when_template_changed(files):
    template, system, user = files
    make_config(template)
    mtime = snapshot_of(system).stat().st_mtime_ns
    make_config(template)
    assert snapshot_of(system).stat().st_mtime_ns == mtime


def test_snapshot_kept_when_system_file_cannot_be_updated(files, monkeypatch):
    template, system, user = files
    snapshot_of(system).parent.mkdir()
    write(snapshot_of(system), dict(template=OLD_TEMPLATE))
    write(system, OLD_TEMPLATE)

    def refuse(path):
        raise PermissionError('read-only')
    monkeypatch.setattr(pymodaq_utils.config, '_backup_config_file', refuse)
    config = make_config(template)
    assert config('general', 'name') == 'old'
    assert toml.load(snapshot_of(system)) == dict(template=OLD_TEMPLATE)  # retried at the next start


def test_plugin_style_subclass_without_reconcile_byte_identical(files):
    """A plugin config (no reconcile) keeps its frozen values: same bytes, no snapshot"""
    template, system, user = files
    write(system, OLD_TEMPLATE)
    write(user, dict(general=dict(name='me')))
    contents = {path: path.read_bytes() for path in (system, user)}
    config = make_config(template, reconcile=False)
    assert {path: path.read_bytes() for path in (system, user)} == contents
    assert not snapshot_of(system).parent.exists() and backups(system) == []
    assert config('general', 'ratio') == 0.25


# Plugin opt-in: config_schema_version + config_migrations

def rename_name(config):
    if 'title' in config.get('general', {}):
        config['general']['name'] = config['general'].pop('title')


def test_version_default_none_and_base_gate_unchanged():
    assert BaseConfig.config_schema_version is None and Config.config_schema_version is None


def test_migration_runs_once_with_backup_single_warning_and_version_in_snapshot(files, caplog):
    template, system, user = files
    write(system, dict(general=dict(title='mine', level=3)))
    write(user, dict(general=dict(title='me')))
    with caplog.at_level(logging.WARNING):
        config = make_config(template, reconcile=False, version=1, migrations={0: rename_name})
    assert config('general', 'name') == 'me' and config('general', 'level') == 3
    assert toml.load(system)['general']['name'] == 'mine' and 'title' not in toml.load(system)['general']
    assert len(backups(system)) == 1 and len(backups(user)) == 1
    messages = [r.getMessage() for r in caplog.records if 'did not match its template' in r.getMessage()]
    assert len(messages) == 1 and 'migration 0->1' in messages[0]
    assert toml.load(snapshot_of(system)) == dict(template=TEMPLATE, schema_version=1)
    assert 'schema_version' not in toml.load(system) and 'schema_version' not in toml.load(user)
    make_config(template, reconcile=False, version=1, migrations={0: rename_name})  # already at 1: nothing runs
    assert len(backups(system)) == 1


def test_failing_migration_leaves_files_and_version_untouched_and_is_retried(files, caplog):
    template, system, user = files
    # complete: the legacy fill-in stays idle
    write(system, dict(TEMPLATE, general=dict(TEMPLATE['general'], title='mine')))
    content = system.read_bytes()

    def broken(config):
        raise KeyError('boom')
    with caplog.at_level(logging.WARNING):
        config = make_config(template, reconcile=False, version=1, migrations={0: broken})
    assert system.read_bytes() == content and backups(system) == [] and not snapshot_of(system).exists()
    assert 'not migrated' in caplog.text and config('general', 'title') == 'mine'
    make_config(template, reconcile=False, version=1, migrations={0: rename_name})
    assert 'title' not in toml.load(system)['general']
    assert toml.load(snapshot_of(system))['schema_version'] == 1


def test_version_bump_recorded_when_both_files_were_deleted(files):
    template, system, user = files
    write(system, dict(general=dict(title='mine', level=3)))
    write(user, dict(general=dict(title='me')))
    make_config(template, reconcile=False, version=1, migrations={0: rename_name})
    assert toml.load(snapshot_of(system))['schema_version'] == 1
    system.unlink()
    user.unlink()
    make_config(template, reconcile=False, version=2, migrations={0: rename_name})
    assert toml.load(snapshot_of(system))['schema_version'] == 2  # fresh files must not be migrated next start


def test_subclass_without_version_byte_identical_files_and_listing(files):
    """a plugin-style subclass with migrations declared but no version: nothing runs, nothing is written"""
    template, system, user = files
    write(system, dict(TEMPLATE, general=dict(TEMPLATE['general'], title='mine')))
    write(user, dict(general=dict(level='high')))
    before = {path: path.read_bytes() for path in (system, user)}
    listing = sorted(path.name for path in system.parent.parent.rglob('*'))
    config = make_config(template, reconcile=False, migrations={0: rename_name})
    assert {path: path.read_bytes() for path in (system, user)} == before
    assert sorted(path.name for path in system.parent.parent.rglob('*')) == listing
    assert config('general', 'level') == 'high'


def test_migration_returning_its_argument_keeps_the_content(files):
    template, system, user = files
    write(system, dict(general=dict(title='mine', level=3)))
    write(user, dict(general=dict(title='me')))

    def rename_and_return(config):
        rename_name(config)
        return config
    config = make_config(template, reconcile=False, version=1, migrations={0: rename_and_return})
    assert config('general', 'name') == 'me' and config('general', 'level') == 3
    assert toml.load(system)['general']['name'] == 'mine' and toml.load(user) == dict(general=dict(name='me'))


def test_one_file_failing_is_retried_alone_and_the_other_not_migrated_twice(files, caplog):
    template, system, user = files
    write(system, dict(general=dict(level=3)))
    write(user, dict(general=dict(bad=1, level=5)))

    def times_ten(config):
        if 'bad' in config['general']:
            raise ValueError('bad user file')
        config['general']['level'] *= 10
    for _ in range(3):
        make_config(template, reconcile=False, version=1, migrations={0: times_ten})
        assert toml.load(system)['general']['level'] == 30 and toml.load(user)['general']['level'] == 5
    assert toml.load(snapshot_of(system))['file_versions'] == dict(system=1, user=0)
    user_content = toml.load(user)
    user_content['general'].pop('bad')
    write(user, user_content)
    make_config(template, reconcile=False, version=1, migrations={0: times_ten})
    assert toml.load(system)['general']['level'] == 30 and toml.load(user)['general']['level'] == 50
    assert toml.load(snapshot_of(system)) == dict(template=TEMPLATE, schema_version=1)


def test_warning_wording_fits_resets_and_migrations(files, caplog):
    template, system, user = files
    write(system, dict(general=dict(title='mine')))
    with caplog.at_level(logging.WARNING):
        make_config(template, reconcile=False, version=1, migrations={0: rename_name})
    assert 'migration 0->1' in caplog.text and 'values reset to the template' not in caplog.text
