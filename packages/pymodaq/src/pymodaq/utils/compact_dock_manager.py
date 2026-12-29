"""Manager for compact docks with stacked module rows.

Three-layer hierarchy
---------------------
CompactDockManager   – generic row manager, no module knowledge
ModuleCompactDock    – adds module awareness, alignment, lock wiring
ActuatorCompactDock  – actuator-specific alignment/actions
DetectorCompactDock  – detector-specific alignment/actions
"""

from dataclasses import dataclass
from typing import Callable, Optional, Tuple, Union, TYPE_CHECKING
from qtpy import QtWidgets, QtCore
from qtpy.QtCore import Qt, Signal
from pymodaq_gui.utils import Dock, DockArea
from pymodaq_gui.managers.action_manager import ActionManager
from pymodaq_gui.managers.toolbar_extras import ToolbarExtras
from pymodaq_gui.qt_utils import follow_toolbar_style, toolbar_style_signaller
from pymodaq_gui.utils.styling import create_icon
from pymodaq_gui.utils.widgets.collapsible_widget import CollapsibleWidget
from pymodaq_gui.utils.widgets.label import ElidedLabel
from pymodaq_gui.utils.widgets.toolbar_columns import line_up, shrink_column, spare_width
from pymodaq_gui.plotting.utils.plot_utils import get_dock_layout_menu
from pymodaq.control_modules.enums import ActionIconNames
from pymodaq.control_modules.row_preferences import remember_acquisition_mode

try:
    from pymodaq_utils.config import GlobalConfig as _PymConfig
    _pymodaq_config = _PymConfig()
except Exception:
    _pymodaq_config = None

if TYPE_CHECKING:
    from pymodaq.control_modules.daq_move import DAQ_Move
    from pymodaq.control_modules.daq_viewer import DAQ_Viewer


# ── Control-panel placement ────────────────────────────────────────────────────
# Maps a position name to the parameters needed to build the CollapsibleWidget
# and the orientation of the control toolbar.
#
#   direction            – collapse/expand direction passed to CollapsibleWidget
#   content_before_toggle – True  → [content][toggle]   (right / top panels)
#                           False → [toggle][content]   (left  / bottom panels)
#   horizontal           – True  → modules_row uses QHBoxLayout (left/right)
#                           False → outer_vlay puts collapsible above/below main
#   toggle_symbol        – arrow char shown when the panel is *collapsed*
#   toolbar_orient       – Qt orientation of the control toolbar
#
_PANEL_POSITIONS: dict = {
    'right':  dict(direction='left', content_before_toggle=True,
                   horizontal=True, toggle_symbol='◀',
                   toolbar_orient=Qt.Orientation.Vertical),
    'left':   dict(direction='right', content_before_toggle=False,
                   horizontal=True, toggle_symbol='▶',
                   toolbar_orient=Qt.Orientation.Vertical),
    'top':    dict(direction='bottom', content_before_toggle=False,
                   horizontal=False, toggle_symbol='▼',
                   toolbar_orient=Qt.Orientation.Horizontal),
    'bottom': dict(direction='top', content_before_toggle=True,
                   horizontal=False, toggle_symbol='▲',
                   toolbar_orient=Qt.Orientation.Horizontal),
}
_POSITION_CYCLE = ('right', 'bottom', 'left', 'top')

# Maps each position to the icon that represents it visually.
# 'dock_to_left' shows the panel on the left; its h-mirror = panel on the right.
# 'dock_to_bottom' shows the panel at the bottom; its v-mirror = panel at the top.
_POSITION_ICONS: dict = {
    'left':  dict(icon_name='dock_to_left', flip_h=True, flip_v=False),
    'right':   dict(icon_name='dock_to_left', flip_h=False, flip_v=False),
    'bottom': dict(icon_name='dock_to_bottom', flip_h=False, flip_v=False),
    'top':    dict(icon_name='dock_to_bottom', flip_h=False, flip_v=True),
}


def _read_panel_position() -> str:
    """Read the saved control-panel position from PyMoDAQ config (default: 'right')."""
    try:
        pos = _pymodaq_config('pymodaq', 'compact_dock', 'control_panel_position')
        if pos in _PANEL_POSITIONS:
            return pos
    except Exception:
        pass
    return 'right'


def _save_panel_position(position: str) -> None:
    """Persist the control-panel position to PyMoDAQ config (best-effort)."""
    try:
        _pymodaq_config['pymodaq', 'compact_dock', 'control_panel_position'] = position
    except Exception:
        pass


def _name_min_chars() -> int:
    """How short the names of the rows may get, in characters"""
    try:
        return max(int(_pymodaq_config('pymodaq', 'compact_dock', 'name_min_chars')), 1)
    except Exception:  # no configuration, or edited by hand
        return 12


# Action names that should be disabled while the dock-level lock is active: never what stops an actuator.
LOCKABLE_ACTIONS = frozenset({
    # actuator — buttons
    'move_abs_green', 'move_abs_red', 'move_rel_plus', 'move_rel_minus', 'reset_value',
    'get_value', 'refresh_value',
    # actuator — spinboxes
    'abs_green', 'abs_red', 'rel_move',
    # detector
    'snap', 'grab', 'save_current', 'background_snap', 'background_subtract',
})


# narrowed in a dock too narrow for its rows, in this order
SHRINKING_COLUMNS = ('slider', 'value', 'setpoint')
EXTRA_COLUMNS = ('relative_move', 'second_setpoint')  # extras having a column, the first one folded first


@dataclass
class _RowData:
    toolbar: QtWidgets.QWidget
    module: object = None   # DAQ_Move | DAQ_Viewer | None
    align: Optional[Callable[[], dict]] = None  # returns {group_name: widget}, for a row that is not a module's
    collective: object = None  # a row that is not a module's, reached by the collective actions and the lock


def _columns_getter(align: Union[dict, Callable[[], dict], None]) -> Optional[Callable[[], dict]]:
    """What returns the widgets of a row to line up, from the *align* of :meth:`CompactDockManager.add_widget`"""
    if callable(align) or not align:
        return align or None
    columns = dict(align)
    return lambda: columns


# ─────────────────────────────────────────────────────────────────────────────
# Layer 1 — generic base
# ─────────────────────────────────────────────────────────────────────────────

class CompactDockManager(QtCore.QObject, ActionManager):
    """Generic compact-dock manager.

    Manages a vertical (or horizontal) stack of toolbar rows inside a
    :class:`QMainWindow` embedded in a :class:`Dock`. 

    Signals
    -------
    lock_changed(bool)
        Emitted when the lock action is toggled.  *True* = locked.
    """

    lock_changed = Signal(bool)

    def __init__(self, title: str, dockarea: DockArea,
                 orientation: Qt.Orientation = Qt.Orientation.Vertical,
                 layout_config_path: Union[Tuple[str, ...], None] = None, **kwargs):
        """
        Parameters
        ----------
        title:
            Title of the dock.
        dockarea:
            Parent dock area.
        orientation:
            Vertical → top-to-bottom row stacking; Horizontal → left-to-right.
        layout_config_path: tuple[str, ...] or None
            If given, a title-bar menu sets and persists the orientation, overriding `orientation`.
        """
        QtCore.QObject.__init__(self)

        self.dock = Dock(title)
        self.dockarea = dockarea

        self._layout_menu = None
        if layout_config_path is not None:
            self._layout_menu = get_dock_layout_menu(
                self.dock, layout_config_path, on_change=self._on_layout_orientation_changed)
            orientation = self._layout_menu.orientation
        self.orientation = orientation

        self.toolbar_area = (
            Qt.ToolBarArea.TopToolBarArea if orientation == Qt.Orientation.Vertical
            else Qt.ToolBarArea.LeftToolBarArea
        )

        # ── Control toolbar (collective actions, pinned to the collapsible panel)
        self.control_toolbar = QtWidgets.QToolBar("Controls")
        follow_toolbar_style(self.control_toolbar)
        self.control_toolbar.setFloatable(False)
        self.control_toolbar.setMovable(False)

        # ── Outer container ────────────────────────────────────────────────────
        self._outer_container = QtWidgets.QWidget()
        self._outer_vlay = QtWidgets.QVBoxLayout(self._outer_container)
        self._outer_vlay.setContentsMargins(0, 0, 0, 0)
        self._outer_vlay.setSpacing(0)
        self.dock.addWidget(self._outer_container)

        # QMainWindow handles toolbar drag-and-drop for module rows.
        # Its position in the layout is determined by _apply_position.
        self.main_window = QtWidgets.QMainWindow()

        # Zero-height central widget so QMainWindow shrinks to its toolbar rows
        _central = QtWidgets.QWidget()
        _central.setFixedHeight(0)
        self.main_window.setCentralWidget(_central)

        # Will be built/rebuilt by _apply_position
        self.collapsible_widget = None
        self._modules_row = None
        self._panel_position = None
        self._position_btn = None   # QToolButton created in _create_actions

        ActionManager.__init__(self, toolbar=self.control_toolbar)

        self._rows: dict[QtWidgets.QWidget, _RowData] = {}
        self.is_locked = False
        self._create_actions()

        # Apply initial position from config
        self._apply_position(_read_panel_position())

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def modules(self):
        """Live view of all non-None module instances in row order."""
        return [r.module for r in self._rows.values() if r.module is not None]

    # ── Action setup ──────────────────────────────────────────────────────────

    def _create_actions(self):
        """Create the lock action and the position picker.  Subclasses call ``super()`` first."""
        self.add_action('lock', 'Lock', icon_name='lock_open_right', checkable=True,
                        toolbar=self.control_toolbar,
                        tip='Lock/Unlock all module actions',
                        icon_checked='lock', icon_color='green', icon_checked_color='orange')
        self.connect_action('lock', self.toggle_lock)

        # ── Position picker: QToolButton with a drop-down menu ─────────────────
        # Each entry shows the icon for that position and checks itself when active.
        self._position_menu = QtWidgets.QMenu(self._position_btn)
        _labels = {'right': 'Dock right', 'left': 'Dock left',
                   'top': 'Dock top', 'bottom': 'Dock bottom'}
        for pos, cfg in _POSITION_ICONS.items():
            icon = create_icon(cfg['icon_name'], flip_h=cfg['flip_h'], flip_v=cfg['flip_v'])
            act = self._position_menu.addAction(icon, _labels[pos])
            act.setCheckable(True)
            act.setData(pos)
            act.triggered.connect(lambda checked, p=pos: self._apply_position(p))

        self._position_btn = QtWidgets.QToolButton()
        self._position_btn.setMenu(self._position_menu)
        self._position_btn.setToolTip('Control panel position')
        self._position_btn.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.control_toolbar.addWidget(self._position_btn)

    # ── Row management ────────────────────────────────────────────────────────

    def _configure_toolbar(self, toolbar: QtWidgets.QToolBar):
        toolbar.setFloatable(False)
        toolbar.setMovable(True)
        toolbar.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        toolbar.setAllowedAreas(self.toolbar_area)
        toolbar.setOrientation(
            Qt.Orientation.Horizontal if self.orientation == Qt.Orientation.Vertical
            else Qt.Orientation.Vertical,
        )

    def _on_layout_orientation_changed(self, orientation: Qt.Orientation):
        """Re-stack the row toolbars in the new orientation."""
        if orientation == self.orientation:
            return
        self.orientation = orientation
        self.toolbar_area = (
            Qt.ToolBarArea.TopToolBarArea if orientation == Qt.Orientation.Vertical
            else Qt.ToolBarArea.LeftToolBarArea
        )

        rows = list(self._rows.values())
        for i, row in enumerate(rows):
            if i > 0:
                self.main_window.removeToolBarBreak(row.toolbar)
            self.main_window.removeToolBar(row.toolbar)
        for i, row in enumerate(rows):
            self._configure_toolbar(row.toolbar)
            if i > 0:
                self.main_window.addToolBarBreak(self.toolbar_area)
            self.main_window.addToolBar(self.toolbar_area, row.toolbar)
            # QMainWindow.removeToolBar() hides the toolbar as a side effect;
            # addToolBar() does not undo that on its own.
            row.toolbar.show()

    def add_widget(self, widget: QtWidgets.QWidget,
                   create_toolbar: bool = True,
                   module=None, align: Union[dict, Callable[[], dict], None] = None, collective=None):
        """Add a row to the compact dock.

        Parameters
        ----------
        widget:
            Widget to display.  When *create_toolbar* is False this must
            already be a :class:`QToolBar`.
        create_toolbar:
            If True a wrapper :class:`QToolBar` is created around *widget*.
            If False *widget* itself is used as the toolbar row.
        module:
            Associated module instance (stored for external inspection via
            :attr:`modules`).  The base class never calls methods on it.
        align:
            For a row that is not a module's: ``{group_name: widget}``, lined up with the modules' widgets of
            the same group (``'name'``...) by a subclass that aligns its rows; or a callable returning it, for a row
            whose widgets change (see :meth:`ModuleCompactDock.update_alignment`).
        collective:
            For a row that is not a module's: an object with ``collective_action(name) -> QAction | None`` (its
            action for the dock's action *name* on all rows: ``'snap'``, ``'grab'``...) and
            ``set_locked(locked)``, reached by a subclass's collective actions and lock.
        """
        if create_toolbar:
            toolbar = QtWidgets.QToolBar()
            toolbar.addWidget(widget)
        else:
            toolbar = widget

        self._configure_toolbar(toolbar)

        if self._rows:
            self.main_window.addToolBarBreak(self.toolbar_area)
        self.main_window.addToolBar(self.toolbar_area, toolbar)

        self._rows[widget] = _RowData(toolbar=toolbar, module=module, align=_columns_getter(align),
                                      collective=collective)

    def replace_widget(self, old: QtWidgets.QWidget, new: QtWidgets.QToolBar, module=None,
                       align: Union[dict, Callable[[], dict], None] = None, collective=None) -> None:
        """Put the toolbar *new* in place of the row *old*, where it is in the dock (the arguments as for
        :meth:`add_widget`, *new* being a toolbar)"""
        row = self._rows[old]
        self._configure_toolbar(new)
        self.main_window.insertToolBar(row.toolbar, new)  # just before it, after the break before it
        self.main_window.removeToolBar(row.toolbar)
        if old is not row.toolbar:
            row.toolbar.deleteLater()
        self._rows = {(new if widget is old else widget):
                      (_RowData(toolbar=new, module=module, align=_columns_getter(align), collective=collective)
                       if widget is old else data)
                      for widget, data in self._rows.items()}
        new.show()

    def remove_widget(self, widget: QtWidgets.QWidget) -> bool:
        """Remove a row from the compact dock.

        Returns True when the dock is now empty.
        """
        keys = list(self._rows.keys())
        if widget not in keys:
            return len(self._rows) == 0

        idx = keys.index(widget)
        row = self._rows.pop(widget)

        # removeToolBarBreak(t) removes the break *before* t.
        if idx > 0:
            self.main_window.removeToolBarBreak(row.toolbar)
        elif len(keys) > 1:
            # First row removed; orphaned break now sits before the new first row.
            self.main_window.removeToolBarBreak(self._rows[keys[1]].toolbar)

        self.main_window.removeToolBar(row.toolbar)

        # Only delete the wrapper toolbar, not the module's own toolbar.
        if widget is not row.toolbar:
            row.toolbar.deleteLater()

        return len(self._rows) == 0

    # ── Dock positioning ───────────────────────────────────────────────────────

    def show(self, position: str = "top", relative_to: Optional[Dock] = None):
        """Show the dock in the dockarea."""
        if relative_to:
            self.dockarea.addDock(self.dock, position, relative_to)
        else:
            self.dockarea.addDock(self.dock, position)

    def close(self):
        """Close and clean up the dock."""
        self.dock.close()

    # ── Lock ──────────────────────────────────────────────────────────────────

    def toggle_lock(self, checked: bool):
        """Set the lock state and emit :attr:`lock_changed`."""
        self.is_locked = checked
        self.lock_changed.emit(checked)

    # ── Collapsible panel position ─────────────────────────────────────────────

    def _apply_position(self, position: str):
        """Rebuild the collapsible-panel layout for *position*.

        Tears down the existing ``collapsible_widget`` and ``_modules_row``
        (if any), then recreates them according to ``_PANEL_POSITIONS[position]``.
        Saves the new position to config.
        """
        if position not in _PANEL_POSITIONS:
            position = 'right'
        params = _PANEL_POSITIONS[position]

        # -- Tear down existing layout -----------------------------------
        # Detach main_window from whatever layout it currently lives in.
        self.main_window.setParent(None)

        if self.collapsible_widget is not None:
            # Save control_toolbar before deleting the collapsible wrapper.
            self.control_toolbar.setParent(None)
            self.collapsible_widget.setParent(None)
            self.collapsible_widget.deleteLater()
            self.collapsible_widget = None

        if self._modules_row is not None:
            self._modules_row.setParent(None)
            self._modules_row.deleteLater()
            self._modules_row = None

        # Flush any widgets still referenced by the outer layout.
        while self._outer_vlay.count():
            item = self._outer_vlay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)

        # -- Update control_toolbar orientation --------------------------
        self.control_toolbar.setOrientation(params['toolbar_orient'])

        # -- Create new collapsible widget -------------------------------
        # toggle_symbol is the collapsed-state arrow; CollapsibleWidget flips
        # it via symbol_map when the panel is expanded.
        toggle_btn = QtWidgets.QPushButton(params['toggle_symbol'])
        if params['horizontal']:
            toggle_btn.setFixedWidth(16)
        else:
            toggle_btn.setFixedHeight(16)

        self.collapsible_widget = CollapsibleWidget(
            toggle_widget=toggle_btn,
            collapsible_widget=self.control_toolbar,
            direction=params['direction'],
            content_before_toggle=params['content_before_toggle'],
        )

        # -- Place widgets in the outer layout ---------------------------
        if params['horizontal']:
            # Left / right: collapsible panel sits beside the toolbar rows.
            self._modules_row = QtWidgets.QWidget()
            hlay = QtWidgets.QHBoxLayout(self._modules_row)
            hlay.setContentsMargins(0, 0, 0, 0)
            hlay.setSpacing(0)
            if position == 'right':
                hlay.addWidget(self.main_window)
                hlay.addWidget(self.collapsible_widget)
            else:  # 'left'
                hlay.addWidget(self.collapsible_widget)
                hlay.addWidget(self.main_window)
            self._outer_vlay.addWidget(self._modules_row)
        else:
            # Top / bottom: collapsible panel stacks above/below toolbar rows.
            self._modules_row = None
            if position == 'top':
                self._outer_vlay.addWidget(self.collapsible_widget)
                self._outer_vlay.addWidget(self.main_window)
            else:  # 'bottom'
                self._outer_vlay.addWidget(self.main_window)
                self._outer_vlay.addWidget(self.collapsible_widget)

        self._panel_position = position
        _save_panel_position(position)
        self._update_position_btn_icon()

    def _update_position_btn_icon(self):
        """Sync the position button's icon and menu check-marks with the current position."""
        if self._position_btn is None:
            return
        cfg = _POSITION_ICONS.get(self._panel_position, _POSITION_ICONS['right'])
        self._position_btn.setIcon(
            create_icon(cfg['icon_name'], flip_h=cfg['flip_h'], flip_v=cfg['flip_v']),
        )
        menu = self._position_btn.menu()
        if menu is not None:
            for act in menu.actions():
                act.setChecked(act.data() == self._panel_position)

    def _cycle_position(self):
        """Advance to the next position in :data:`_POSITION_CYCLE`."""
        try:
            idx = _POSITION_CYCLE.index(self._panel_position)
        except ValueError:
            idx = -1
        next_pos = _POSITION_CYCLE[(idx + 1) % len(_POSITION_CYCLE)]
        self._apply_position(next_pos)


# ─────────────────────────────────────────────────────────────────────────────
# Layer 2 — module-aware middle layer
# ─────────────────────────────────────────────────────────────────────────────

class ModuleCompactDock(CompactDockManager):
    """Adds module awareness, cross-row alignment, and lock wiring.

    Subclasses provide alignment hints via :meth:`_get_module_align_widgets`.
    """

    def __init__(self, title: str, dockarea: DockArea,
                 orientation: Qt.Orientation = Qt.Orientation.Vertical,
                 layout_config_path: Union[Tuple[str, ...], None] = None):
        self._followed_extras: list[ToolbarExtras] = []
        super().__init__(title, dockarea, orientation, layout_config_path=layout_config_path)
        self.lock_changed.connect(self._apply_lock)
        self._realign_timer = QtCore.QTimer(self, singleShot=True, interval=0)
        # the buttons get their text, or lose it: lined up again once they all did
        self._realign_timer.timeout.connect(self._update_alignment)
        toolbar_style_signaller.style_changed.connect(self._realign_later)
        self.main_window.installEventFilter(self)

    # ── Public API ────────────────────────────────────────────────────────────

    def add_module(self, module):
        """Add a module's toolbar as a new row."""
        super().add_widget(module.ui.toolbar, create_toolbar=False, module=module)
        self._update_alignment()

    def remove_module(self, module) -> bool:
        """Remove a module row.  Returns True when the dock is now empty."""
        is_empty = super().remove_widget(module.ui.toolbar)
        self._update_alignment()
        return is_empty

    def add_widget(self, widget: QtWidgets.QWidget, create_toolbar: bool = True, module=None,
                   align: Union[dict, Callable[[], dict], None] = None, collective=None):
        super().add_widget(widget, create_toolbar=create_toolbar, module=module, align=align,
                           collective=collective)
        if align:
            self._update_alignment()
        if collective is not None and self.is_locked:
            collective.set_locked(True)

    def replace_widget(self, old: QtWidgets.QWidget, new: QtWidgets.QToolBar, module=None,
                       align: Union[dict, Callable[[], dict], None] = None, collective=None) -> None:
        previous = self._rows[old]
        super().replace_widget(old, new, module=module, align=align, collective=collective)
        self._update_alignment()
        if previous.collective is not None:
            previous.collective.set_locked(False)
        if collective is not None and self.is_locked:
            collective.set_locked(True)

    def remove_widget(self, widget: QtWidgets.QWidget) -> bool:
        row = self._rows.get(widget)
        is_empty = super().remove_widget(widget)
        if row is not None and row.align is not None:
            self._update_alignment()
        if row is not None and row.collective is not None:
            row.collective.set_locked(False)  # the lock is this dock's
        return is_empty

    # ── Alignment hook ────────────────────────────────────────────────────────

    def _get_module_align_widgets(self, module) -> dict:
        """Return ``{group_name: widget}`` pairs for cross-row alignment.

        Override in subclasses to supply the actual widgets.
        """
        return {}

    def update_alignment(self):
        """Line the rows up again: one of their aligned widgets changed (a row's name)"""
        self._update_alignment()

    def _aligned_rows(self) -> list[dict]:
        """For each row, its widget in each column"""
        return [*(self._get_module_align_widgets(module) for module in self.modules),
                *(row.align() for row in self._rows.values() if row.align is not None)]

    @QtCore.Slot()
    def _update_alignment(self):
        """Give each column a common width across all rows, then make the rows fit the dock."""
        line_up(self._aligned_rows())
        for extras in self._extras_of_rows().values():
            if not any(extras is known for known in self._followed_extras):
                self._followed_extras.append(extras)
                extras.layout_changed.connect(self._realign_later)
        self._fit_rows()

    @QtCore.Slot()
    def _realign_later(self, *_) -> None:
        self._realign_timer.start()

    # ── Narrow dock ───────────────────────────────────────────────────────────

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if (event.type() == QtCore.QEvent.Type.Resize and watched is self.main_window
                and event.size().width() != event.oldSize().width()):
            self._fit_rows()
        return super().eventFilter(watched, event)

    def _extras_of_rows(self) -> dict[QtWidgets.QToolBar, ToolbarExtras]:
        """The extras of the rows having some, by their toolbar"""
        extras = {}
        for row in self._rows.values():
            owner = row.module.ui if row.module is not None else row.collective
            if isinstance(getattr(owner, 'extras', None), ToolbarExtras):
                extras[row.toolbar] = owner.extras
        return extras

    @staticmethod
    def _fixed_width(toolbar: QtWidgets.QToolBar, extras: Optional[ToolbarExtras]) -> int:
        """The width of the row as it is, without what can be folded; the cells of the extras having one are closed"""
        toolbar.layout().invalidate()  # not done by its widgets while it is not shown
        width = toolbar.sizeHint().width()
        if extras is not None:
            width -= sum(
                extras.width_of(key) for key in extras.keys()
                if key not in EXTRA_COLUMNS and extras.is_shown(key) and not extras.must_stay(key))
        return width

    def _fit_rows(self) -> None:
        """Make the rows fit a dock too narrow for them, one thing after the other, until they do: shorten their names,
        all by as much; put in the ``⋯`` menu, starting from the end, the extras of the rows too long, then the relative
        moves and the second setpoints of all; narrow the columns of the values. The rest stays in place, and the dock is
        never narrower than it: an actuator can always be stopped."""
        extras = self._extras_of_rows()
        rows = self._aligned_rows()
        if self.orientation != Qt.Orientation.Vertical or not self._rows:  # otherwise each row is a column of its own
            self.main_window.setMinimumWidth(0)
            for row_extras in extras.values():
                row_extras.fold(0)
            return
        available = self.main_window.width()
        columns = {column: [row[column] for row in rows if row.get(column) is not None]
                   for column in (*SHRINKING_COLUMNS, *EXTRA_COLUMNS)}
        line_up([{column: row.get(column) for column in SHRINKING_COLUMNS} for row in rows])
        cells = [cell for column in EXTRA_COLUMNS for cell in columns[column]]
        for cell in cells:
            cell.setFixedWidth(0)
        names = [row['name'] for row in rows if isinstance(row.get('name'), ElidedLabel)]
        width = max((name.sizeHint().width() for name in names), default=0)
        shortest = min(max((name.width_for(_name_min_chars()) for name in names), default=0), width)
        for name in names:
            name.setFixedWidth(width)

        # what each row takes: always, and with its extras
        fixed = {row.toolbar: self._fixed_width(row.toolbar, extras.get(row.toolbar)) for row in self._rows.values()}
        outputs = {toolbar: sum(row_extras.width_of(key) for key in row_extras.output_keys()
                                if row_extras.wants_room(key) and not row_extras.must_stay(key))
                   for toolbar, row_extras in extras.items()}
        wide = {key: max((row_extras.width_of(key) for row_extras in extras.values() if row_extras.wants_room(key)),
                         default=0) for key in EXTRA_COLUMNS}
        base = max(fixed.values())
        values = [columns[column] for column in SHRINKING_COLUMNS]
        self.main_window.setMinimumWidth(max(base - (width - shortest) - sum(map(spare_width, values)), 0))

        everything = base + max(outputs.values(), default=0) + sum(wide.values())
        shortened = max(min(width, width + available - everything), shortest)
        for name in names:
            name.setFixedWidth(shortened)
        available += width - shortened
        folded = set()
        for key in EXTRA_COLUMNS:
            if base + sum(wide[column] for column in EXTRA_COLUMNS if column not in folded) > available:
                folded.add(key)
        for column in EXTRA_COLUMNS:
            for cell in columns[column]:
                cell.setFixedWidth(0 if column in folded else wide[column])
        base_columns = sum(wide[column] for column in EXTRA_COLUMNS if column not in folded)
        for toolbar, row_extras in extras.items():
            row_extras.fold(fixed[toolbar] + base_columns + outputs[toolbar] - available, also=folded)
        missing = base + base_columns - available
        for widgets in values:
            missing = shrink_column(widgets, missing)

    # ── Collective action helper ───────────────────────────────────────────────

    def _actions_of_rows(self, action_name: str) -> list:
        """The action *action_name* of each row that has one"""
        actions = [module.ui.get_action(action_name) for module in self.modules if module.ui.has_action(action_name)]
        actions += [row.collective.collective_action(action_name) for row in self._rows.values()
                    if row.collective is not None]
        return [action for action in actions if action is not None]

    def _apply_to_modules(self, action_name: str, checked: bool = None):
        """Trigger *action_name* on every module that exposes it.

        Parameters
        ----------
        action_name:
            Name of the action as registered in the module's ActionManager.
        checked:
            For checkable actions, the desired target state.  The action is
            triggered only when its current state differs, so the connected
            slot is always called with the correct value.
            Pass ``None`` for non-checkable (one-shot) actions.
        """
        for action in self._actions_of_rows(action_name):
            if checked is None:
                action.trigger()
            elif action.isChecked() != checked:
                action.trigger()

    # ── Lock wiring ───────────────────────────────────────────────────────────

    def _apply_lock(self, locked: bool):
        """Enable/disable lockable actions on every module."""
        for module in self.modules:
            for name in LOCKABLE_ACTIONS:
                if not module.ui.has_action(name):
                    continue
                module.ui.set_action_enabled(name, not locked)
                # set_action_enabled calls setEnabled on the stored object, which
                # for a WidgetActionProxy is the proxy shell (inherits QWidget.setEnabled)
                # and does NOT forward to the wrapped widget via __getattr__.
                # Explicitly disable the underlying widget when present.
                widget = getattr(module.ui.get_action(name), 'widget', None)
                if widget is not None:
                    widget.setEnabled(not locked)
            module.ui.lock_panel(locked)
        for row in self._rows.values():
            if row.collective is not None:
                row.collective.set_locked(locked)


# ─────────────────────────────────────────────────────────────────────────────
# Layer 3 — specialisations
# ─────────────────────────────────────────────────────────────────────────────

class _InstrumentsDock(ModuleCompactDock):
    """The rows of the modules and of the devices' quantities, with the same columns

    Its Snap and Grab, one button, act on all its rows. The button shows Grab as running as soon as a row grabs, so a
    click then stops them all."""

    SNAP = 'snap'  # the names of the actions of the rows, and of the dock's own
    GRAB = 'grab'
    KIND = 'modules'

    def __init__(self, *args, **kwargs):
        self._followed_grabs: list = []
        super().__init__(*args, **kwargs)

    def add_module(self, module):
        module.ui.set_module_look(True)
        super().add_module(module)

    def _get_module_align_widgets(self, module) -> dict:
        return module.ui.alignment

    def _update_alignment(self):
        super()._update_alignment()
        self._follow_grabs()  # the rows are not the same

    def _follow_grabs(self) -> None:
        for action in self._actions_of_rows(self.GRAB):
            if not any(action is known for known in self._followed_grabs):
                self._followed_grabs.append(action)
                action.toggled.connect(self._show_running)
        self._show_running()

    @QtCore.Slot()
    def _show_running(self, *_) -> None:
        self.set_action_checked(self.GRAB, any(action.isChecked() for action in self._actions_of_rows(self.GRAB)))

    def _grab_all(self, grab: bool) -> None:
        self._apply_to_modules(self.GRAB, grab)
        self._show_running()  # a closed one did not start

    def _create_actions(self):
        super()._create_actions()
        self.control_toolbar.addSeparator()
        self.add_action(self.SNAP, 'Snap', icon_name=ActionIconNames.SNAP,
                        auto_toolbar=False,
                        tip=f'Snap all {self.KIND}')
        self.connect_action(self.SNAP, lambda: self._apply_to_modules(self.SNAP))

        self.add_action(self.GRAB, 'Grab', icon_name=ActionIconNames.GRAB,
                        checkable=True, auto_toolbar=False,
                        tip=f'Grab all {self.KIND}; while one is grabbing, stop them all',
                        icon_checked=ActionIconNames.GRAB_STOP, icon_checked_color='green')
        self.connect_action(self.GRAB, lambda checked: self._grab_all(checked))
        self.acquisition_button = self.add_action_modes({'snap': self.SNAP, 'grab': self.GRAB},
                                                        toolbar=self.control_toolbar)
        remember_acquisition_mode(self.acquisition_button, _pymodaq_config, self.dock.name())


class ActuatorCompactDock(_InstrumentsDock):
    """Compact dock specialised for DAQ_Move (actuator) modules."""

    SNAP = 'get_value'
    GRAB = 'refresh_value'
    KIND = 'actuators'

    def _create_actions(self):
        super()._create_actions()
        self.add_action('show_graph', 'Graph', icon_name='bid_landscape',
                        checkable=True, toolbar=self.control_toolbar,
                        tip='Show/Hide graphs on all actuators',
                        icon_checked='bid_landscape_disabled',
                        icon_color='green', icon_checked_color='red', checked=True)
        self.connect_action('show_graph', lambda checked: self._apply_to_modules('show_graph', checked))


class DetectorCompactDock(_InstrumentsDock):
    """Compact dock specialised for DAQ_Viewer (detector) modules."""

    KIND = 'detectors'

    def _create_actions(self):
        super()._create_actions()
        self.add_action('show_graphs', 'Show', icon_name='bid_landscape',
                        checkable=True, toolbar=self.control_toolbar,
                        tip='Show/Hide graphs on all detectors',
                        icon_checked='bid_landscape_disabled',
                        icon_color='green', icon_checked_color='red')
        self.connect_action('show_graphs', lambda checked: self._apply_to_modules('show_graphs', checked))
