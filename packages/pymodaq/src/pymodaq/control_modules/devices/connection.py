"""Connection settings: what a device needs to reach its hardware (a port, an address, a serial number)

A device class marks them in its ``params`` with ``'connection': True``. They belong to the experiment, which
says which hardware is where; the other settings (the tuning) belong to the states. The experiment keeps only
these, and a state leaves them out. A group is never one itself: its children are, one by one.

Qt-free: the experiment's side reads the class's ``params`` dicts, the GUI side asks a live ``Parameter``.
"""
from __future__ import annotations

import copy
from typing import Any

__all__ = ['CONNECTION', 'connection_params', 'connection_paths', 'connection_settings', 'connection_state',
           'is_connection', 'state_values']

CONNECTION = 'connection'  # the option of a param marking it as a connection setting


def connection_params(params: list) -> list[dict]:
    """The connection params of *params*, in copies, inside copies of the groups holding them

    Groups holding none are left out, and the dicts of *params* are left untouched.
    """
    kept = []
    for entry in params:
        if not isinstance(entry, dict):
            continue
        children = entry.get('children')
        if children:
            inner = connection_params(children)
            if inner:
                group = {key: value for key, value in entry.items() if key != 'children'}
                group['children'] = inner
                kept.append(group)
        elif entry.get(CONNECTION, False):
            kept.append(copy.deepcopy(entry))
    return kept


def connection_paths(params: list) -> list[tuple[str, ...]]:
    """The paths (names from the settings root) of the connection params of *params*, in order"""
    paths: list[tuple[str, ...]] = []
    for entry in connection_params(params):
        _collect(entry, (), paths)
    return paths


def _collect(entry: dict, parent: tuple[str, ...], paths: list[tuple[str, ...]]) -> None:
    path = parent + (entry['name'],)
    if entry.get('children'):
        for child in entry['children']:
            _collect(child, path, paths)
    else:
        paths.append(path)


def connection_state(params: list, state: dict | None) -> dict | None:
    """*state* (a settings tree's ``saveState``, as ``{'children': ...}``) reduced to the connection settings of
    *params*: what an experiment entry gives a device at load"""
    if state is None:
        return None
    return {'children': _reduce(state.get('children', {}), connection_params(params))}


def _reduce(children: dict, kept: list[dict]) -> dict:
    reduced = {}
    for entry in kept:
        name = entry['name']
        if name not in children:
            continue
        child = children[name]
        if entry.get('children'):
            child = dict(child)
            child['children'] = _reduce(child.get('children', {}), entry['children'])
        reduced[name] = child
    return reduced


def state_values(state: dict) -> dict[tuple[str, ...], Any]:
    """The values a settings state (``{'children': ...}``) holds, by path"""
    values: dict[tuple[str, ...], Any] = {}

    def walk(children: dict, parent: tuple[str, ...]) -> None:
        for name, child in children.items():
            if child.get('children'):
                walk(child['children'], parent + (name,))
            elif 'value' in child:
                values[parent + (name,)] = child['value']
    walk(state.get('children', {}), ())
    return values


def is_connection(param: Any) -> bool:
    """Whether the live ``Parameter`` *param* is a connection setting"""
    return bool(param.opts.get(CONNECTION, False)) and not param.hasChildren()


def connection_settings(settings: Any) -> list[tuple[tuple[str, ...], Any]]:
    """The connection settings of the live settings tree *settings*, as ``(path, Parameter)``, in order"""
    found = []

    def walk(param: Any) -> None:
        for child in param.children():
            if is_connection(child):
                found.append((tuple(settings.childPath(child)), child))
            walk(child)
    walk(settings)
    return found
