"""What a host of device rows shares: rows lined up, a device's rows under its instrument bar, a quantity's settings.

Both hosts use them: the standalone :class:`~pymodaq.control_modules.devices.gui.device_window.DeviceWindow` and the
Dashboard's :class:`~pymodaq.utils.managers.instruments.host.DeviceHost` (a device's own dock, the common docks), so a
device looks and behaves the same in both.
"""
from __future__ import annotations

from qtpy import QtWidgets

from pymodaq_gui.parameter import Parameter, ParameterTree
from pymodaq_gui.plotting.utils.plot_utils import DetachablePanel
from pymodaq_gui.utils import Dock
from pymodaq_gui.utils.widgets.widget_with_label_title import WidgetWithLabelTitle
from pymodaq_utils.config import GlobalConfig

from pymodaq.control_modules.devices.capabilities import Access, Quantity
from pymodaq.control_modules.devices.controller import Controller
from pymodaq.control_modules.devices.gui.instrument_bar import InstrumentBar
from pymodaq.control_modules.devices.gui.quantity_row import QuantityRow
from pymodaq.control_modules.devices.gui.utils import caption_width

__all__ = ['AlignedRows', 'DeviceRows', 'QuantitySettings', 'settings_panel']

config = GlobalConfig()


def settings_panel(widget: WidgetWithLabelTitle, dock: Dock | None, title: str, is_shown) -> DetachablePanel:
    """A settings panel shown in *dock*, or floating, as a control module's settings are: same config entries
    (``settings_as_popup``, ``settings_dock_layout``)"""
    return DetachablePanel(widget, dock, title, detached=config('pymodaq', 'control_modules', 'settings_as_popup'),
                           layout_config_path=('pymodaq', 'control_modules', 'settings_dock_layout'),
                           is_shown=is_shown)


class AlignedRows:
    """Rows shown together, lined up: a column none of them fills (a value box among measurements) dropped, and
    with *names*, their names as wide as the longest, so their actions line up without blank space"""

    def __init__(self, names: bool = True):
        self.rows: list[QuantityRow] = []
        self.names = names

    def add(self, row: QuantityRow) -> None:
        self.rows.append(row)
        self._align()

    def remove(self, row: QuantityRow) -> None:
        self.rows.remove(row)
        self._align()

    def replace(self, old: QuantityRow, new: QuantityRow) -> None:
        self.rows[self.rows.index(old)] = new
        self._align()

    def realign(self) -> None:
        self._align()

    def _align(self) -> None:
        width = caption_width(row.caption_label.text() for row in self.rows)
        used = set().union(*(row.used_slots for row in self.rows))
        for row in self.rows:
            if self.names:
                row.set_name_width(width)
            row.show_slots(used)


class DeviceRows(AlignedRows):
    """A device's rows under its header (an :class:`InstrumentBar`), whose Snap all and Grab all act on them"""

    def __init__(self, bar: InstrumentBar):
        super().__init__()
        self.bar = bar
        bar.set_collective_rows(lambda: self.rows)
        self.widget = QtWidgets.QWidget()
        self.layout = QtWidgets.QVBoxLayout(self.widget)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.layout.addWidget(bar.toolbar)

    def add(self, row: QuantityRow) -> None:
        self.layout.addWidget(row.toolbar)
        row.toolbar.show()
        super().add(row)

    def remove(self, row: QuantityRow) -> None:
        self.layout.removeWidget(row.toolbar)
        row.toolbar.setParent(None)
        super().remove(row)

    def replace(self, old: QuantityRow, new: QuantityRow) -> None:
        self.layout.insertWidget(self.layout.indexOf(old.toolbar), new.toolbar)
        new.toolbar.show()
        self.layout.removeWidget(old.toolbar)
        old.toolbar.setParent(None)
        super().replace(old, new)


class QuantitySettings:
    """The settings of one row's quantity (bounds, epsilon, wait time, timeout), as a tree in a settings panel

    Parameters
    ----------
    title : str
        The panel's title.
    values : dict
        ``wait_time`` (ms) and ``timeout`` (s): the values shown first; ``epsilon`` too, for a control with a
        readback (see :meth:`has_epsilon`), in *units*.
    settings_dock : Dock, optional
        Where the panel is shown when attached; None: always floating.
    timeout_tip : str
        The Timeout entry's tooltip.
    units : str
        The control's units: Epsilon's.
    bounds : dict, optional
        A control's Bounds group (a parameter's dict), shown first; None: none.
    """

    def __init__(self, title: str, values: dict, settings_dock: Dock | None, timeout_tip: str = '',
                 units: str = '', bounds: dict | None = None):
        move = [{'title': 'Epsilon:', 'name': 'epsilon', 'type': 'float', 'min': 0., 'value': values['epsilon'],
                 'suffix': units, 'tip': 'A move is done once its readback is within epsilon of the target, in the '
                                         "control's units; 0: as soon as the device confirms it"}] \
            if 'epsilon' in values else []
        self.tree = Parameter.create(name='settings', type='group', children=([bounds] if bounds else []) + [
            {'title': 'Move', 'name': 'move', 'type': 'group', 'visible': bool(move), 'children': move},
            {'title': 'Acquisition', 'name': 'acquisition', 'type': 'group', 'children': [
                {'title': 'Wait time (ms):', 'name': 'wait_time', 'type': 'int', 'min': 0,
                 'value': values['wait_time'],
                 'tip': 'The pause from the end of a reading to the start of the next, while grabbed'},
                {'title': 'Timeout (s):', 'name': 'timeout', 'type': 'float', 'min': 0.001, 'decimals': 6,
                 'value': values['timeout'], 'tip': timeout_tip}]}])
        self.view = ParameterTree(showHeader=False)
        self.view.setParameters(self.tree, showTop=False)
        self.widget = WidgetWithLabelTitle(title, closable=True, attachable=True, expand_subwidget=True)
        self.widget.insert_widget(self.view)
        self.panel = settings_panel(self.widget, settings_dock, title, is_shown=lambda: self.shown)
        self.shown = False

    @staticmethod
    def has_epsilon(quantity: Quantity) -> bool:
        """Whether the quantity's settings have an Epsilon: a control with a readback to compare with its target"""
        return quantity.access is Access.CONTROL and bool(quantity.readback)

    @staticmethod
    def timeout_tip(controller: Controller, quantity: Quantity) -> str:
        """The Timeout entry's tooltip: what it bounds, and its default"""
        tip = ('How long a move may take to reach its target before it fails' if quantity.access is Access.CONTROL
               else 'How long a reading may take before it fails')
        return f'{tip}; {controller.default_timeout(quantity.name):g} s by default'

    def show(self, show: bool) -> None:
        self.shown = show
        self.panel.show(show)

    def close(self) -> None:
        self.shown = False
        self.panel.close()
