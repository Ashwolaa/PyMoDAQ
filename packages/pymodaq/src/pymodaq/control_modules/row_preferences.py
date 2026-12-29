"""What the user chose for one row of a compact dock (a module's or a device quantity's), kept in their configuration:
the mode of its acquisition button and which extras it has pinned. And for all rows: the extras pinned on every row of
a kind, and the columns hidden in a dock.

It is about the user's screen, so it is not in the experiment.
"""
from __future__ import annotations

from dataclasses import dataclass
from weakref import WeakSet

from pymodaq_utils.config import ConfigError

from pymodaq_gui.managers.action_group import ActionModeButton
from pymodaq_gui.managers.toolbar_extras import ToolbarExtras

__all__ = ['RowKind', 'hidden_columns', 'kind_pins', 'remember_acquisition_mode', 'remember_pins', 'save_hidden_columns',
           'save_kind_pins', 'show_kind_pins']

ACQUISITION_MODE_PATH = ('pymodaq', 'viewer', 'acquisition_mode')
PINS_PATH = ('pymodaq', 'compact_dock', 'pinned')
KIND_PINS_PATH = ('pymodaq', 'compact_dock', 'pinned_by_kind')
COLUMNS_PATH = ('pymodaq', 'compact_dock', 'columns')

# a missing entry, or one edited by hand into something else
_UNREADABLE = (ConfigError, KeyError, TypeError, IndexError, AttributeError)


@dataclass(frozen=True)
class RowKind:
    """The rows having the same extras, pinned together: those of a type of legacy module, or of one quantity of a type
    of device"""
    name: str  # in the configuration
    title: str


_extras_of_kind: dict[str, WeakSet[ToolbarExtras]] = {}  # of the rows there are now, wherever they are


def remember_acquisition_mode(button: ActionModeButton, config, key: str) -> None:
    """Set *button* to the last mode picked for the row *key*, by default to the preferred one
    (``default_acquisition`` in the configuration), and save the next ones; an empty *key* saves nothing"""
    try:
        button.set_mode(config('pymodaq', 'viewer', 'default_acquisition')[0])
    except _UNREADABLE:
        pass
    if not key:
        return
    path = (*ACQUISITION_MODE_PATH, key)
    try:
        button.set_mode(config(*path))
    except _UNREADABLE:
        pass

    def save(mode: str) -> None:
        config[path] = mode  # written to the user's file when the application quits

    button.mode_changed.connect(save)


def remember_pins(extras: ToolbarExtras, config, key: str, kind: RowKind | None = None) -> None:
    """Pin the extras the user pinned for the row *key*, else for all rows of its *kind*, and save the next changes; an
    empty *key* saves nothing"""
    if kind is not None:
        extras.set_default_pins(kind_pins(config, kind.name))
        _extras_of_kind.setdefault(kind.name, WeakSet()).add(extras)
    if not key:
        return
    extras.restore_pins(_read_flags(config, (*PINS_PATH, key)))

    def save(name: str, pinned: bool) -> None:
        config[(*PINS_PATH, key, name)] = pinned

    def forget() -> None:
        config[(*PINS_PATH, key)] = {}

    extras.pin_changed.connect(save)
    extras.pins_reset.connect(forget)


def _read_flags(config, path: tuple[str, ...]) -> dict[str, bool]:
    """The yes/no entries at *path*, by name; none if there is nothing readable"""
    try:
        return {name: flag for name, flag in dict(config(*path)).items() if isinstance(flag, bool)}
    except (*_UNREADABLE, ValueError):
        return {}


# ── For all rows ──────────────────────────────────────────────────────────────

def kind_pins(config, kind: str) -> dict[str, bool]:
    """The extras the user pinned, or unpinned, on all rows of a kind"""
    return _read_flags(config, (*KIND_PINS_PATH, kind))


def show_kind_pins(kind: str, pins: dict[str, bool]) -> None:
    """Have all the present rows of a kind show *pins*, without saving them"""
    for extras in list(_extras_of_kind.get(kind, ())):
        try:
            extras.set_default_pins(pins)
        except RuntimeError:  # its toolbar was deleted
            _extras_of_kind[kind].discard(extras)


def save_kind_pins(config, kind: str, pins: dict[str, bool]) -> None:
    config[(*KIND_PINS_PATH, kind)] = dict(pins)
    show_kind_pins(kind, pins)


def hidden_columns(config, dock: str) -> set[str]:
    """The columns the user hides in a *dock* (``'actuators'`` or ``'detectors'``)"""
    return {name for name, shown in _read_flags(config, (*COLUMNS_PATH, dock)).items() if not shown}


def save_hidden_columns(config, dock: str, hidden: set[str]) -> None:
    config[(*COLUMNS_PATH, dock)] = {name: False for name in sorted(hidden)}
