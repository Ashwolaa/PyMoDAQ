"""What a host of device rows shares: rows lined up, a device's rows under its instrument bar, a quantity's settings.

Both hosts use them: the standalone :class:`~pymodaq.control_modules.devices.gui.device_window.DeviceWindow` and the
Dashboard's :class:`~pymodaq.utils.managers.instruments.host.DeviceHost` (a device's own dock, the common docks), so a
device looks and behaves the same in both.
"""
from __future__ import annotations

from qtpy import QtWidgets
from qtpy.QtCore import QObject, Signal

from pymodaq_gui.parameter import Parameter, ParameterTree
from pymodaq_gui.plotting.utils.plot_utils import DetachablePanel
from pymodaq_gui.utils import Dock
from pymodaq_gui.utils.widgets.widget_with_label_title import WidgetWithLabelTitle
from pymodaq_utils.config import GlobalConfig
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.control_modules.devices.capabilities import Access, Quantity
from pymodaq.control_modules.devices.controller import Controller
from pymodaq.control_modules.devices.gui.instrument_bar import InstrumentBar
from pymodaq.control_modules.devices.gui.quantity_row import QuantityRow
from pymodaq.control_modules.devices.gui.utils import SLOTS
from pymodaq.control_modules.row_fitting import Row, RowFitter

__all__ = ['AlignedRows', 'DeviceRows', 'QuantitySettings', 'settings_panel']

config = GlobalConfig()
logger = set_logger(get_module_name(__file__))


def settings_panel(widget: WidgetWithLabelTitle, dock: Dock | None, title: str, is_shown) -> DetachablePanel:
    """A settings panel shown in *dock*, or floating, as a control module's settings are: same config entries
    (``settings_as_popup``, ``settings_dock_layout``)"""
    return DetachablePanel(widget, dock, title, detached=config('pymodaq', 'control_modules', 'settings_as_popup'),
                           layout_config_path=('pymodaq', 'control_modules', 'settings_dock_layout'),
                           is_shown=is_shown)


class AlignedRows:
    """Rows shown together: a column none of them fills (a value box among measurements) is dropped. Among the legacy
    modules (*common*), the dock they are in lines them up, with the modules' own rows"""

    def __init__(self, common: bool = True):
        self.rows: list[QuantityRow] = []
        self.common = common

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
        used = set().union(*(row.used_slots for row in self.rows))
        for row in self.rows:
            # a column of the actuators may be used by a legacy module only
            row.show_slots(SLOTS if self.common and row.access is Access.CONTROL else used)


class DeviceRows(AlignedRows):
    """A device's rows under its header (an :class:`InstrumentBar`), whose Snap all and Grab all act on them

    They are lined up, and fit the width of :attr:`widget` as those of a compact dock do (see
    :func:`~pymodaq.control_modules.row_fitting.fit_rows`)."""

    def __init__(self, bar: InstrumentBar):
        super().__init__(common=False)
        self.bar = bar
        bar.set_collective_rows(lambda: self.rows)
        self.widget = QtWidgets.QWidget()
        self.layout = QtWidgets.QVBoxLayout(self.widget)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.layout.addWidget(bar.toolbar)
        self._fitter = RowFitter(self.widget, lambda: [Row(row.toolbar, row.alignment, row.extras)
                                                       for row in self.rows])

    def _align(self) -> None:
        super()._align()
        self._fitter.align()

    def realign(self) -> None:
        super().realign()
        for row in self.rows:
            self.bar.follow_row(row)  # a part of it may have been hidden or shown

    def add(self, row: QuantityRow) -> None:
        self.layout.addWidget(row.toolbar)
        row.toolbar.show()
        super().add(row)
        self.bar.follow_row(row)

    def remove(self, row: QuantityRow) -> None:
        self.layout.removeWidget(row.toolbar)
        row.toolbar.setParent(None)
        super().remove(row)
        self.bar.unfollow_row(row)

    def replace(self, old: QuantityRow, new: QuantityRow) -> None:
        self.layout.insertWidget(self.layout.indexOf(old.toolbar), new.toolbar)
        new.toolbar.show()
        self.layout.removeWidget(old.toolbar)
        old.toolbar.setParent(None)
        super().replace(old, new)
        self.bar.unfollow_row(old)
        self.bar.follow_row(new)


TIMEOUT_TOLERANCE_S = 1e-9  # a timeout typed back this close to its default is its default
EPSILON_TOLERANCE = 1e-12  # and an epsilon to its declared one


class QuantitySettings(QObject):
    """The settings of one row's quantity (its gear), as a flat tree in a settings panel, each named for what it
    bounds:

    - a control: first its **Bounds** (Set bounds, Min, Max), or **Allowed values** (a tick each) for a discrete one;
    - a control with a readback: **Epsilon** (in its units), **Settle timeout** (the device confirming the target,
      then the readback reaching it within epsilon), **Wait time**;
    - a control without one: **Write timeout** (the device confirming the target), **Wait time**;
    - a measurement: **Read timeout**, **Wait time**.

    It shows the controller's values (the ones in force) and the wait time given. An edit is sent once, cleaned, as
    :attr:`edited`; the gear applies nothing itself: the host decides (the standalone window puts it on the
    controller, see :func:`~pymodaq.control_modules.devices.quantity_settings.apply_quantity_settings`, the
    Dashboard saves it first). Its entries are ``bounds``, ``epsilon``, ``timeout`` and ``wait_time``
    (:meth:`entry`), whatever their titles.

    Parameters
    ----------
    title : str
        The panel's title.
    settings_dock : Dock, optional
        Where the panel is shown when attached; None: always floating.
    quantity : Quantity
        The quantity heading the row.
    controller : Controller
        Its device's: the values shown first, and the defaults an edit is compared with.
    wait_time : int
        The row's wait time (ms), shown first.
    """

    edited = Signal(str, object)
    """(entry, value): ``timeout`` (s, None: its default), ``epsilon`` (None: the declared one), ``bounds``
    (``(lo, hi)``, the allowed values, None: none), ``wait_time`` (ms). Bounds are sent only when they change, and
    never with Min above Max."""

    def __init__(self, title: str, settings_dock: Dock | None, quantity: Quantity, controller: Controller,
                 wait_time: int):
        super().__init__()
        self._name = quantity.name
        self._controller = controller
        self._showing = False  # values put in from elsewhere: not sent
        name = quantity.name
        bounds = self._bounds_group(controller.bounds(name)) if quantity.access is Access.CONTROL else None
        self._bounds = controller.bounds(name) if bounds else None  # the last shown or sent
        children = [bounds] if bounds else []
        if self.has_epsilon(quantity):
            children.append(
                {'title': 'Epsilon:', 'name': 'epsilon', 'type': 'float', 'min': 0., 'value': controller.epsilon(name),
                 'suffix': quantity.units,
                 'tip': f'A write is settled once its readback is within epsilon of the target, in the control\'s '
                        f'units (0: as soon as the device confirms it); '
                        f'{controller.default_epsilon(name):g} declared'})
        default = f'{controller.default_timeout(name):g} s by default'
        if quantity.access is Access.CONTROL:
            timeout = ('Settle timeout (s):', 'How long a write may take to settle: the device confirming the '
                       f'target, then the readback reaching it within epsilon; {default}') if quantity.readback else \
                ('Write timeout (s):', f'How long the device may take to confirm a target; {default}')
        else:
            timeout = ('Read timeout (s):', f'How long a reading may take; {default}')
        children += [
            {'title': timeout[0], 'name': 'timeout', 'type': 'float', 'min': 0.001, 'decimals': 6,
             'value': controller.timeout(name), 'tip': timeout[1]},
            {'title': 'Wait time (ms):', 'name': 'wait_time', 'type': 'int', 'min': 0, 'value': int(wait_time),
             'tip': 'The pause from the end of a reading to the start of the next, while grabbed'
                    + (' (the readback\'s)' if quantity.readback else '')}]
        self.tree = Parameter.create(name='settings', type='group', children=children)
        if bounds:
            self.tree.child('bounds').sigTreeStateChanged.connect(self._on_bounds_edited)
        if self.has_epsilon(quantity):
            self.entry('epsilon').sigValueChanged.connect(self._on_epsilon_edited)
        self.entry('timeout').sigValueChanged.connect(self._on_timeout_edited)
        self.entry('wait_time').sigValueChanged.connect(self._on_wait_time_edited)
        self.view = ParameterTree(showHeader=False)
        self.view.setParameters(self.tree, showTop=False)
        self.widget = WidgetWithLabelTitle(title, closable=True, attachable=True, expand_subwidget=True)
        self.widget.insert_widget(self.view)
        self.panel = settings_panel(self.widget, settings_dock, title, is_shown=lambda: self.shown)
        self.shown = False

    @property
    def quantity(self) -> Quantity:
        """Its quantity as it is now: its controller owns it (one following its setting is replaced)"""
        return self._controller.quantity(self._name)

    def entry(self, name: str) -> Parameter:
        """The entry ``bounds``, ``epsilon``, ``timeout`` or ``wait_time``"""
        return self.tree.child(name)

    @staticmethod
    def has_epsilon(quantity: Quantity) -> bool:
        """Whether the quantity's settings have an Epsilon: a control with a readback to compare with its target"""
        return quantity.access is Access.CONTROL and bool(quantity.readback)

    def show_values(self, values: dict) -> None:
        """Show *values* (entries as :attr:`edited` sends them; one the gear does not have is left out), e.g. the
        ones in force after an edit was refused or a preset loaded; nothing is sent"""
        self._showing = True
        try:
            for name, value in values.items():
                if name not in self.tree.names:
                    continue
                if name == 'bounds':
                    self._bounds = value
                    group = self.tree.child('bounds')
                    with group.treeChangeBlocker():
                        self._show_bounds(group, value)
                elif name == 'timeout':
                    self.entry(name).setValue(self._controller.default_timeout(self.quantity.name)
                                              if value is None else value)
                elif name == 'epsilon':
                    self.entry(name).setValue(self._controller.default_epsilon(self.quantity.name)
                                              if value is None else value)
                else:
                    self.entry(name).setValue(value)
        finally:
            self._showing = False

    def show(self, show: bool) -> None:
        self.shown = show
        self.panel.show(show)

    def close(self) -> None:
        self.shown = False
        self.panel.close()

    # ── Edits, cleaned once ──

    def _on_timeout_edited(self, _param, value: float) -> None:
        if not self._showing:
            default = self._controller.default_timeout(self.quantity.name)
            self.edited.emit('timeout', None if abs(value - default) < TIMEOUT_TOLERANCE_S else value)

    def _on_epsilon_edited(self, _param, value: float) -> None:
        if not self._showing:
            default = self._controller.default_epsilon(self.quantity.name)
            self.edited.emit('epsilon', None if abs(value - default) < EPSILON_TOLERANCE else value)

    def _on_wait_time_edited(self, _param, value: int) -> None:
        if not self._showing:
            self.edited.emit('wait_time', int(value))

    def _on_bounds_edited(self, *_args) -> None:
        if self._showing:
            return
        bounds = self._bounds_of_group(self.tree.child('bounds'))
        if bounds is not None and not self.quantity.values and bounds[0] > bounds[1]:
            logger.warning(f'{self.quantity.name}: Min is above Max, the bounds are not changed')
            return
        if bounds != self._bounds:
            self._bounds = bounds
            self.edited.emit('bounds', bounds)

    # ── The Bounds group ──

    def _bounds_group(self, bounds) -> dict:
        """Set bounds, Min and Max for a continuous control, a tick per value for a discrete one (ticked: allowed),
        showing *bounds*"""
        quantity = self.quantity
        tip = ('What the control may be set to, by any writer (this row, a scan, a script): it narrows the declared '
               'range')
        if quantity.values:
            allowed = list(quantity.values) if bounds is None else bounds
            return {'title': 'Allowed values', 'name': 'bounds', 'type': 'group', 'tip': tip, 'children': [
                {'title': str(value), 'name': f'value{index}', 'type': 'bool', 'value': value in allowed}
                for index, value in enumerate(quantity.values)]}
        lo, hi = (quantity.lo, quantity.hi) if bounds is None else bounds
        declared = {key: value for key, value in (('min', quantity.lo), ('max', quantity.hi)) if value is not None}
        suffix = {'suffix': quantity.units, 'siPrefix': False} if quantity.units else {}
        return {'title': 'Bounds', 'name': 'bounds', 'type': 'group', 'tip': tip, 'children': [
            {'title': 'Set bounds:', 'name': 'on', 'type': 'bool', 'value': bounds is not None},
            {'title': 'Min:', 'name': 'lo', 'type': 'float', 'value': 0.0 if lo is None else lo, **declared, **suffix},
            {'title': 'Max:', 'name': 'hi', 'type': 'float', 'value': 1.0 if hi is None else hi, **declared, **suffix}]}

    def _bounds_of_group(self, group: Parameter) -> tuple | list | None:
        """The bounds the group shows; None when they leave the declared range as is"""
        values = self.quantity.values
        if values:
            allowed = [value for index, value in enumerate(values) if group.child(f'value{index}').value()]
            return None if len(allowed) == len(values) else allowed
        if not group.child('on').value():
            return None
        return group.child('lo').value(), group.child('hi').value()

    def _show_bounds(self, group: Parameter, bounds) -> None:
        values = self.quantity.values
        if values:
            allowed = list(values) if bounds is None else bounds
            for index, value in enumerate(values):
                group.child(f'value{index}').setValue(value in allowed)
            return
        group.child('on').setValue(bounds is not None)
        if bounds is not None:
            for name, value in zip(('lo', 'hi'), bounds):
                if value is not None:
                    group.child(name).setValue(value)
