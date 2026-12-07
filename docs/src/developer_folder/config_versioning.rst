.. _config_versioning:

Versioning a plugin configuration template
==========================================

A plugin can ship a configuration template (a ``.toml`` file) and read it through a subclass of
:class:`pymodaq_utils.config.BaseConfig`. When a later release of the plugin renames a key, changes the type of a value
or moves a section, the files already written on the users' computers no longer match the template. This page
explains how to let ``BaseConfig`` repair them. The mechanism is opt-in: a plugin that changes nothing keeps the
previous behaviour.

What happens without opting in
------------------------------

``BaseConfig.load`` reads the system-wide file, adds to it the keys that are in the template but missing from the file
(``check_config``), then overlays the user file. Values already in the files are never touched. Only the four core
configuration classes (the ones of ``pymodaq_utils``, ``pymodaq_data``, ``pymodaq_gui`` and ``pymodaq``, which set
``_reconcile_on_load = True``) also reconcile their files with the template on load. ``_reconcile_on_load`` is not
inherited: a subclass of one of them, or of ``BaseConfig``, gets ``False`` unless it sets the attribute itself in its
own class body.

Opting in
---------

Set ``config_schema_version`` to an integer on your subclass. A value other than ``None`` switches on the
reconcile on load for this class, and enables the migrations:

.. code-block:: python

    from pathlib import Path
    from pymodaq_utils.config import BaseConfig


    def _rename_timeout(config: dict):
        # runs on the *sparse* user file: every key may be absent
        section = config.get('camera')
        if isinstance(section, dict) and 'timeout' in section:
            section['timeout_ms'] = section.pop('timeout')


    class Config(BaseConfig):
        config_name = 'config_my_plugin'
        config_template_path = Path(__file__).parent.joinpath('resources/config_template.toml')
        config_schema_version = 1
        config_migrations = {0: _rename_timeout}   # upgrades version 0 -> 1

``config_migrations`` is a dict ``{v: fn}`` where ``fn(config)`` upgrades a file from version ``v`` to ``v + 1``. The
function receives the content of the file as a dict. It can modify it in place, or return a new dict (which then
replaces the content). To go from version ``n`` to ``config_schema_version``, the functions registered for
``n``, ``n + 1``, ... are applied in order; a version without an entry is skipped.

What a load does
----------------

For the system file and the user file, when they exist (``BaseConfig._reconcile_files``):

#. The migrations from the stored version of the file to ``config_schema_version`` are run.
#. The file is reconciled with the template: a value whose type differs from the template one is reset to the template
   value, missing keys are added (to the system file only, the user file holds overrides), and a system value still
   equal to the previous default takes the new default. Keys unknown to the template are kept. Integers and floats are
   considered of the same type, booleans are not.
#. If anything changed, the file is copied to ``<file>.<timestamp>.bak`` (the last 3 copies are kept) when a value was
   reset or a migration ran, then rewritten atomically. One warning lists the reset keys and the migrations.

Where the version is stored
---------------------------

The version is **not** written in the user's ``.toml`` file. It is stored in the template snapshot,
``<config folder>/.template_snapshots/<config_name>.toml`` (key ``schema_version``, and ``file_versions`` when the
system and user files are at different versions). A file with no stored version (the first load after opting in)
counts as version 0: that is why the first migration is registered under key ``0``.

A migration that fails
----------------------

The version is recorded per file. If a migration raises an exception, that file is not rewritten by the reconcile, a warning names the
file and the error, and only that file is retried at the next start; a file already migrated is not migrated again. The
same holds when a file cannot be written (a read-only system file for instance): it keeps its version and the load goes
on as without reconcile. In both cases ``load`` still reads the system file afterwards and, as without opting in,
adds the keys missing from the template to it (``check_config``), so the system file can change even though its
migration failed.

A new installation has no file to migrate: the system file is copied from the template and is recorded at the current
version.

Write migrations that tolerate missing keys
-------------------------------------------

.. warning::

   The migrations run on the file as it is on disk. The user file is **sparse**: it contains only the values the user
   changed, so most keys, and even whole sections, are missing from it. A migration written as
   ``config['camera']['timeout']`` raises ``KeyError`` on such a file, and the file then stays unmigrated at every
   start. Use ``dict.get``, test ``in`` before reading or popping, and check the type of what you find, as in the
   example above.

Also keep in mind:

* A migration must be safe to run on both files, the full system one and the sparse user one.
* Do not rely on the template defaults inside a migration: missing keys of the system file are added by the
  reconcile *after* the migrations.
* Under pytest nothing is reconciled (one warning is logged) unless both files are inside the folder given by the
  ``PYMODAQ_CONFIG_DIR`` environment variable. Point it to a temporary folder to test a migration.

Checklist
---------

#. Change the template of the plugin.
#. Raise ``config_schema_version`` by one and register ``{old_version: migration}`` in ``config_migrations``.
#. Write the migration tolerant to missing keys.
#. Test it with a temporary ``PYMODAQ_CONFIG_DIR`` containing a file of the old shape and a sparse one.
