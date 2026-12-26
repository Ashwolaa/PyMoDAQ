"""What a device plugin is: a class deriving from :class:`Device`, declaring quantities"""
from __future__ import annotations

from typing import Any

from pymodaq.control_modules.devices.capabilities import declared_quantities

__all__ = ['RESERVED_NAMES', 'Device']

RESERVED_NAMES = frozenset({'params', 'open', 'close', 'read', 'write', 'commit_settings', 'push_reading'})
"""The names PyMoDAQ gives a meaning on a plugin: no quantity can have one, it would replace it"""


class Device:
    """The base class of a device plugin

    A plugin declares its quantities as class attributes, with ``control()`` and ``measurement()``, and defines::

        class MyStage(Device):
            params = [{'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1'}]  # its settings, if any
            x = control(units='mm', lo=0, hi=10, readback=True)

            def open(self, settings):  # mandatory: connect to the instrument
            def close(self):  # mandatory: disconnect from it (``pass`` if there is nothing to close)

            def read(self, names):  # mandatory if a measurement has no get=, setting= or push=True
                return {name: reading, ...}
            def write(self, name, value):  # mandatory if a control has no set=, setting= or get=STORED

            def commit_settings(self, param):  # optional: a setting changed, *param* being its Parameter

    PyMoDAQ makes the plugin, without arguments, each time the device opens. ``__init__`` and all these methods run in
    the device's own thread, one at a time. Raising is how one says it failed: the message is shown to the user.

    - ``read`` gets the names to read, those wanted at the same time together, and answers with a dict of the reading of
      each: a number, an array, a label for a discrete quantity, or data (``DataRaw``) with its own axes and units. A
      ``DataToExport`` does too. A name left out is a failed read of that quantity only.
    - ``write`` returning means the instrument was told, not that a move is over: a ``readback=`` says when it is.
      The value is then kept as ``self.<name>``.
    - ``commit_settings`` is called for each setting changed from outside (by the user, or by a write to a ``setting=``
      control) and each button of the settings pressed; not for the changes the plugin makes itself, which the user
      sees at once.
    - ``self.push_reading(name, reading)`` is given by PyMoDAQ before :meth:`open`: the plugin calls it, from any
      thread, for each new reading of a ``push=True`` measurement.

    ``read`` and ``write`` are not defined here, so that a plugin deriving from its instrument's driver too can be told
    from one that forgot them. What a class must define is checked when its device is added, and by ``check_plugin``
    (see :mod:`~pymodaq.control_modules.devices.declaration_check`).
    """

    params: list = []

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        taken = sorted(RESERVED_NAMES & set(declared_quantities(cls)))
        if taken:
            raise ValueError(f'{cls.__name__}: no quantity can be named {", ".join(taken)}: reserved for the plugin\'s '
                             f'own methods and settings')

    def open(self, settings: Any) -> None:
        """Connect to the instrument, *settings* being the tree made from :attr:`params`. Raise if it fails:
        :meth:`close` is then called too"""
        raise NotImplementedError(f'{type(self).__name__} defines no open()')

    def close(self) -> None:
        """Disconnect from the instrument. Also called when :meth:`open` failed, maybe before it opened anything"""
        raise NotImplementedError(f'{type(self).__name__} defines no close()')
