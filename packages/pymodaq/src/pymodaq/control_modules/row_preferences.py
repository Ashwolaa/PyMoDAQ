"""What the user chose for one row of a compact dock (a module's or a device quantity's), kept in their configuration:
the mode of its acquisition button and which extras it has pinned.

It is about the user's screen, so it is not in the experiment.
"""
from __future__ import annotations

import re

from pymodaq_utils.config import ConfigError

from pymodaq_gui.managers.action_group import ActionModeButton
from pymodaq_gui.managers.toolbar_extras import ToolbarExtras

__all__ = ['remember_acquisition_mode', 'remember_pins']

ACQUISITION_MODE_PATH = ('pymodaq', 'viewer', 'acquisition_mode')
PINS_PATH = ('pymodaq', 'compact_dock', 'pinned')

# a missing entry, or one edited by hand into something else
_UNREADABLE = (ConfigError, KeyError, TypeError, IndexError, AttributeError)


def _config_key(key: str) -> str:
    """*key*, a title chosen by the user, as a key the ``toml`` package reads back as it wrote it: not one with quotes,
    backslashes or control characters, which even make the file unreadable as the name of a table"""
    return re.sub(r'[%"\\\x00-\x1f\x7f]', lambda match: f'%{ord(match[0]):02X}', key)


def remember_acquisition_mode(button: ActionModeButton, config, key: str) -> None:
    """Set *button* to the last mode picked for the row *key*, by default to the preferred one
    (``default_acquisition`` in the configuration), and save the next ones; an empty *key* saves nothing"""
    try:
        button.set_mode(config('pymodaq', 'viewer', 'default_acquisition')[0])
    except _UNREADABLE:
        pass
    if not key:
        return
    path = (*ACQUISITION_MODE_PATH, _config_key(key))
    try:
        button.set_mode(config(*path))
    except _UNREADABLE:
        pass

    def save(mode: str) -> None:
        config[path] = mode  # written to the user's file when the application quits

    button.mode_changed.connect(save)


def remember_pins(extras: ToolbarExtras, config, key: str) -> None:
    """Pin the extras the user pinned for the row *key*, and save the next changes; an empty *key* saves nothing"""
    if not key:
        return
    path = (*PINS_PATH, _config_key(key))
    try:
        extras.restore_pins(dict(config(*path)))
    except (*_UNREADABLE, ValueError):
        pass

    def save(name: str, pinned: bool) -> None:
        config[(*path, name)] = pinned

    extras.pin_changed.connect(save)
