"""A device's GUI: the standalone window (:mod:`.hardware_module`) and the pieces it is built from.

Each piece is driven by its device's :class:`Controller` only, so a host such as the Dashboard can place them wherever
it wants. None of them touches the plugin or the hardware thread.

- :class:`InstrumentBar`: the device's name, Ini., Settings and status line, and its settings tree.
- :class:`QuantityRow`: one row of a device - a control with its readback and the controls merged into it, or a
  measurement - as a toolbar with its own actions, status LED and state.
- :class:`QuantityViewer`: a standard data viewer subscribed to one quantity - passive, it shows whatever readings
  reach the :class:`Controller`, whoever triggered them.
"""
from pymodaq.control_modules.devices.gui.instrument_bar import InstrumentBar
from pymodaq.control_modules.devices.gui.quantity_row import QuantityRow
from pymodaq.control_modules.devices.gui.quantity_viewer import QuantityViewer

__all__ = ['InstrumentBar', 'QuantityRow', 'QuantityViewer']
