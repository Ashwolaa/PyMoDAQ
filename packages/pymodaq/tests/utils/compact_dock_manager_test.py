# -*- coding: utf-8 -*-
"""Tests for pymodaq.utils.compact_dock_manager."""
from unittest.mock import MagicMock, patch, PropertyMock
import pytest
from qtpy import QtGui, QtWidgets

from pymodaq_gui.managers.toolbar_extras import ToolbarExtras
from pymodaq_gui.utils.widgets.label import ElidedLabel
from pymodaq_gui.utils.widgets.toolbar_columns import set_column_width
from qtpy.QtCore import Qt

from pymodaq_gui.utils import DockArea
from pymodaq.control_modules.row_preferences import RowKind, hidden_columns, kind_pins, remember_pins
from pymodaq.utils.compact_dock_manager import (
    CompactDockManager,
    ModuleCompactDock,
    ActuatorCompactDock,
    DetectorCompactDock,
    LOCKABLE_ACTIONS,
    _PANEL_POSITIONS,
    _POSITION_CYCLE,
    _POSITION_ICONS,
    _read_panel_position,
    _save_panel_position,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_dockarea(qtbot):
    area = DockArea()
    qtbot.addWidget(area)
    area.show()
    return area


def make_manager(qtbot, cls=CompactDockManager):
    area = make_dockarea(qtbot)
    mgr = cls("Test", area)
    qtbot.addWidget(mgr.dock)
    return mgr


def _make_mock_action(checkable=False, checked=False, enabled=True):
    """Return a minimal QAction-like mock."""
    action = MagicMock()
    action.isCheckable.return_value = checkable
    action.isChecked.return_value = checked
    action.isEnabled.return_value = enabled
    return action


def _make_mock_ui(action_names=()):
    """Return a mock module UI with the given action names registered."""
    ui = MagicMock()
    actions = {name: _make_mock_action() for name in action_names}
    ui.has_action.side_effect = lambda n: n in actions
    ui.get_action.side_effect = lambda n: actions[n]
    ui.set_action_enabled.return_value = None
    # toolbar must be a real QToolBar so it can be added to QMainWindow
    ui.toolbar = QtWidgets.QToolBar()
    ui.alignment = {}  # nothing to line up
    return ui, actions


def _make_mock_module(action_names=()):
    """Return a mock module with a minimal UI."""
    module = MagicMock()
    module.ui, actions = _make_mock_ui(action_names)
    return module, actions


# ── _PANEL_POSITIONS sanity checks ────────────────────────────────────────────

class TestPanelPositionsConstants:
    def test_all_four_positions_present(self):
        assert set(_PANEL_POSITIONS.keys()) == {'right', 'left', 'top', 'bottom'}

    def test_cycle_covers_all_positions(self):
        assert set(_POSITION_CYCLE) == set(_PANEL_POSITIONS.keys())
        assert len(_POSITION_CYCLE) == len(_PANEL_POSITIONS)

    @pytest.mark.parametrize("pos", _PANEL_POSITIONS)
    def test_required_keys_present(self, pos):
        params = _PANEL_POSITIONS[pos]
        for key in ('direction', 'content_before_toggle', 'horizontal',
                    'toggle_symbol', 'toolbar_orient'):
            assert key in params, f"'{key}' missing from _PANEL_POSITIONS['{pos}']"

    def test_horizontal_positions_use_hbox(self):
        assert _PANEL_POSITIONS['right']['horizontal'] is True
        assert _PANEL_POSITIONS['left']['horizontal'] is True

    def test_vertical_positions_use_vbox(self):
        assert _PANEL_POSITIONS['top']['horizontal'] is False
        assert _PANEL_POSITIONS['bottom']['horizontal'] is False

    def test_right_collapses_leftward(self):
        assert _PANEL_POSITIONS['right']['direction'] == 'left'

    def test_left_collapses_rightward(self):
        assert _PANEL_POSITIONS['left']['direction'] == 'right'

    def test_top_collapses_downward(self):
        # Panel at top: expand downward (▼)
        assert _PANEL_POSITIONS['top']['direction'] == 'bottom'
        assert _PANEL_POSITIONS['top']['toggle_symbol'] == '▼'

    def test_bottom_collapses_upward(self):
        # Panel at bottom: expand upward (▲)
        assert _PANEL_POSITIONS['bottom']['direction'] == 'top'
        assert _PANEL_POSITIONS['bottom']['toggle_symbol'] == '▲'

    def test_toolbar_orientation_horizontal_for_left_right(self):
        assert _PANEL_POSITIONS['right']['toolbar_orient'] == Qt.Orientation.Vertical
        assert _PANEL_POSITIONS['left']['toolbar_orient'] == Qt.Orientation.Vertical

    def test_toolbar_orientation_horizontal_for_top_bottom(self):
        assert _PANEL_POSITIONS['top']['toolbar_orient'] == Qt.Orientation.Horizontal
        assert _PANEL_POSITIONS['bottom']['toolbar_orient'] == Qt.Orientation.Horizontal


# ── _read_panel_position / _save_panel_position ───────────────────────────────

class TestPanelPositionConfig:
    def test_read_returns_default_when_config_unavailable(self):
        import pymodaq.utils.compact_dock_manager as mod
        orig = mod._pymodaq_config
        mod._pymodaq_config = None
        try:
            assert _read_panel_position() == 'right'
        finally:
            mod._pymodaq_config = orig

    def test_read_returns_default_on_exception(self):
        import pymodaq.utils.compact_dock_manager as mod
        cfg = MagicMock()
        cfg.side_effect = Exception("no config")
        orig = mod._pymodaq_config
        mod._pymodaq_config = cfg
        try:
            assert _read_panel_position() == 'right'
        finally:
            mod._pymodaq_config = orig

    def test_read_returns_valid_saved_value(self):
        import pymodaq.utils.compact_dock_manager as mod
        cfg = MagicMock()
        cfg.return_value = 'bottom'
        orig = mod._pymodaq_config
        mod._pymodaq_config = cfg
        try:
            assert _read_panel_position() == 'bottom'
        finally:
            mod._pymodaq_config = orig

    def test_read_ignores_invalid_saved_value(self):
        import pymodaq.utils.compact_dock_manager as mod
        cfg = MagicMock()
        cfg.return_value = 'diagonal'
        orig = mod._pymodaq_config
        mod._pymodaq_config = cfg
        try:
            assert _read_panel_position() == 'right'
        finally:
            mod._pymodaq_config = orig

    def test_save_does_not_raise_on_none_config(self):
        import pymodaq.utils.compact_dock_manager as mod
        orig = mod._pymodaq_config
        mod._pymodaq_config = None
        try:
            _save_panel_position('left')   # must not raise
        finally:
            mod._pymodaq_config = orig


# ── CompactDockManager.__init__ ───────────────────────────────────────────────

class TestCompactDockManagerInit:
    def test_dock_has_correct_title(self, qtbot):
        mgr = make_manager(qtbot)
        assert mgr.dock.title() == "Test"

    def test_main_window_created(self, qtbot):
        mgr = make_manager(qtbot)
        assert isinstance(mgr.main_window, QtWidgets.QMainWindow)

    def test_control_toolbar_created(self, qtbot):
        mgr = make_manager(qtbot)
        assert isinstance(mgr.control_toolbar, QtWidgets.QToolBar)

    def test_initial_panel_position_is_valid(self, qtbot):
        mgr = make_manager(qtbot)
        assert mgr._panel_position in _PANEL_POSITIONS

    def test_collapsible_widget_created(self, qtbot):
        from pymodaq_gui.utils.widgets.collapsible_widget import CollapsibleWidget
        mgr = make_manager(qtbot)
        assert isinstance(mgr.collapsible_widget, CollapsibleWidget)

    def test_rows_dict_starts_empty(self, qtbot):
        mgr = make_manager(qtbot)
        assert mgr._rows == {}

    def test_is_locked_starts_false(self, qtbot):
        mgr = make_manager(qtbot)
        assert mgr.is_locked is False

    def test_lock_action_exists(self, qtbot):
        mgr = make_manager(qtbot)
        assert mgr.has_action('lock')

    def test_position_btn_created(self, qtbot):
        mgr = make_manager(qtbot)
        assert isinstance(mgr._position_btn, QtWidgets.QToolButton)

    def test_position_btn_has_menu_with_four_entries(self, qtbot):
        mgr = make_manager(qtbot)
        assert mgr._position_btn.menu() is not None
        assert len(mgr._position_btn.menu().actions()) == len(_POSITION_ICONS)


# ── CompactDockManager._apply_position ────────────────────────────────────────

class TestApplyPosition:
    @pytest.mark.parametrize("pos", _PANEL_POSITIONS)
    def test_sets_panel_position(self, qtbot, pos):
        mgr = make_manager(qtbot)
        mgr._apply_position(pos)
        assert mgr._panel_position == pos

    def test_invalid_position_falls_back_to_right(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('diagonal')
        assert mgr._panel_position == 'right'

    def test_right_creates_modules_row(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('right')
        assert mgr._modules_row is not None

    def test_left_creates_modules_row(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('left')
        assert mgr._modules_row is not None

    def test_top_no_modules_row(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('top')
        assert mgr._modules_row is None

    def test_bottom_no_modules_row(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('bottom')
        assert mgr._modules_row is None

    def test_right_main_window_before_collapsible(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('right')
        hlay = mgr._modules_row.layout()
        assert hlay.itemAt(0).widget() is mgr.main_window
        assert hlay.itemAt(1).widget() is mgr.collapsible_widget

    def test_left_collapsible_before_main_window(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('left')
        hlay = mgr._modules_row.layout()
        assert hlay.itemAt(0).widget() is mgr.collapsible_widget
        assert hlay.itemAt(1).widget() is mgr.main_window

    def test_top_collapsible_above_main_window(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('top')
        outer = mgr._outer_vlay
        assert outer.itemAt(0).widget() is mgr.collapsible_widget
        assert outer.itemAt(1).widget() is mgr.main_window

    def test_bottom_main_window_above_collapsible(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('bottom')
        outer = mgr._outer_vlay
        assert outer.itemAt(0).widget() is mgr.main_window
        assert outer.itemAt(1).widget() is mgr.collapsible_widget

    @pytest.mark.parametrize("pos", ('right', 'left'))
    def test_horizontal_toolbar_orientation_is_vertical(self, qtbot, pos):
        mgr = make_manager(qtbot)
        mgr._apply_position(pos)
        assert mgr.control_toolbar.orientation() == Qt.Orientation.Vertical

    @pytest.mark.parametrize("pos", ('top', 'bottom'))
    def test_vertical_toolbar_orientation_is_horizontal(self, qtbot, pos):
        mgr = make_manager(qtbot)
        mgr._apply_position(pos)
        assert mgr.control_toolbar.orientation() == Qt.Orientation.Horizontal

    def test_toggle_symbol_matches_position(self, qtbot):
        """The toggle button text must be the collapsed-state symbol for each position."""
        from pymodaq_gui.utils.widgets.collapsible_widget import CollapsibleWidget
        for pos, params in _PANEL_POSITIONS.items():
            mgr = make_manager(qtbot)
            mgr._apply_position(pos)
            cw = mgr.collapsible_widget
            # CollapsibleWidget stores the initial button text in original_text
            assert cw.original_text == params['toggle_symbol'], \
                f"Position '{pos}': expected '{params['toggle_symbol']}', got '{cw.original_text}'"

    def test_apply_twice_does_not_duplicate_widgets_in_outer_layout(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('right')
        mgr._apply_position('right')
        # Outer layout should contain exactly one _modules_row
        outer = mgr._outer_vlay
        count = outer.count()
        assert count == 1

    def test_apply_position_top_then_right_cleans_up(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('top')
        mgr._apply_position('right')
        # After switching back to horizontal layout, outer should have one _modules_row
        assert mgr._outer_vlay.count() == 1
        assert mgr._modules_row is not None

    def test_apply_position_right_then_top_cleans_up(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('right')
        mgr._apply_position('top')
        # After switching to vertical, outer should have two widgets (collapsible + main_window)
        assert mgr._outer_vlay.count() == 2
        assert mgr._modules_row is None

    def test_control_toolbar_survives_position_change(self, qtbot):
        mgr = make_manager(qtbot)
        original_toolbar = mgr.control_toolbar
        mgr._apply_position('bottom')
        assert mgr.control_toolbar is original_toolbar

    def test_rows_survive_position_change(self, qtbot):
        mgr = make_manager(qtbot)
        widget = QtWidgets.QLabel("row")
        mgr.add_widget(widget, create_toolbar=True)
        mgr._apply_position('left')
        assert widget in mgr._rows


# ── CompactDockManager position button ────────────────────────────────────────

class TestPositionButton:
    def test_position_icons_covers_all_positions(self):
        assert set(_POSITION_ICONS.keys()) == set(_PANEL_POSITIONS.keys())

    def test_position_btn_icon_updated_on_apply(self, qtbot):
        mgr = make_manager(qtbot)
        for pos in _POSITION_ICONS:
            mgr._apply_position(pos)
            # Button must have a non-null icon after each position change
            assert not mgr._position_btn.icon().isNull()

    def test_position_btn_menu_checks_current_position(self, qtbot):
        mgr = make_manager(qtbot)
        for pos in _POSITION_ICONS:
            mgr._apply_position(pos)
            checked = [a for a in mgr._position_btn.menu().actions() if a.isChecked()]
            assert len(checked) == 1
            assert checked[0].data() == pos

    def test_menu_action_triggers_apply_position(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('right')
        # Find the 'left' menu entry and trigger it
        left_act = next(a for a in mgr._position_btn.menu().actions()
                        if a.data() == 'left')
        left_act.trigger()
        assert mgr._panel_position == 'left'

    def test_cycle_position_helper_still_works(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('right')
        mgr._cycle_position()
        assert mgr._panel_position == 'bottom'

    def test_full_cycle_returns_to_start(self, qtbot):
        mgr = make_manager(qtbot)
        mgr._apply_position('right')
        for _ in _POSITION_CYCLE:
            mgr._cycle_position()
        assert mgr._panel_position == 'right'


# ── CompactDockManager row management ─────────────────────────────────────────

class TestRowManagement:
    def test_add_widget_creates_row(self, qtbot):
        mgr = make_manager(qtbot)
        w = QtWidgets.QLabel("hello")
        mgr.add_widget(w)
        assert w in mgr._rows

    def test_add_widget_no_toolbar_wrapping(self, qtbot):
        mgr = make_manager(qtbot)
        tb = QtWidgets.QToolBar()
        mgr.add_widget(tb, create_toolbar=False)
        assert tb in mgr._rows
        assert mgr._rows[tb].toolbar is tb

    def test_remove_widget_returns_true_when_last(self, qtbot):
        mgr = make_manager(qtbot)
        w = QtWidgets.QLabel("hello")
        mgr.add_widget(w)
        assert mgr.remove_widget(w) is True

    def test_remove_widget_returns_false_when_others_remain(self, qtbot):
        mgr = make_manager(qtbot)
        w1 = QtWidgets.QLabel("a")
        w2 = QtWidgets.QLabel("b")
        mgr.add_widget(w1)
        mgr.add_widget(w2)
        assert mgr.remove_widget(w1) is False

    def test_remove_nonexistent_widget(self, qtbot):
        mgr = make_manager(qtbot)
        w = QtWidgets.QLabel("ghost")
        # Should not raise; returns whether dock is empty
        result = mgr.remove_widget(w)
        assert result is True  # dock was empty to begin with

    def test_remove_widget_clears_from_rows(self, qtbot):
        mgr = make_manager(qtbot)
        w = QtWidgets.QLabel("hello")
        mgr.add_widget(w)
        mgr.remove_widget(w)
        assert w not in mgr._rows

    def test_modules_property_only_returns_non_none(self, qtbot):
        mgr = make_manager(qtbot)
        w1 = QtWidgets.QLabel("a")
        w2 = QtWidgets.QLabel("b")
        sentinel = object()
        mgr.add_widget(w1, module=sentinel)
        mgr.add_widget(w2, module=None)
        assert mgr.modules == [sentinel]

    def test_multiple_rows_added_sequentially(self, qtbot):
        mgr = make_manager(qtbot)
        widgets = [QtWidgets.QLabel(str(i)) for i in range(5)]
        for w in widgets:
            mgr.add_widget(w)
        assert len(mgr._rows) == 5


# ── CompactDockManager lock ───────────────────────────────────────────────────

class TestLock:
    def test_toggle_lock_sets_is_locked(self, qtbot):
        mgr = make_manager(qtbot)
        mgr.toggle_lock(True)
        assert mgr.is_locked is True
        mgr.toggle_lock(False)
        assert mgr.is_locked is False

    def test_toggle_lock_emits_signal(self, qtbot):
        mgr = make_manager(qtbot)
        received = []
        mgr.lock_changed.connect(received.append)
        mgr.toggle_lock(True)
        assert received == [True]
        mgr.toggle_lock(False)
        assert received == [True, False]


# ── ModuleCompactDock ─────────────────────────────────────────────────────────

class TestModuleCompactDock:
    def test_add_module_registers_row(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        module, _ = _make_mock_module()
        mgr.add_module(module)
        assert module.ui.toolbar in mgr._rows

    def test_remove_module_returns_true_when_empty(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        module, _ = _make_mock_module()
        mgr.add_module(module)
        assert mgr.remove_module(module) is True

    def test_remove_module_returns_false_when_others_remain(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        m1, _ = _make_mock_module()
        m2, _ = _make_mock_module()
        mgr.add_module(m1)
        mgr.add_module(m2)
        assert mgr.remove_module(m1) is False

    def test_modules_property_lists_added_modules(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        m1, _ = _make_mock_module()
        m2, _ = _make_mock_module()
        mgr.add_module(m1)
        mgr.add_module(m2)
        assert m1 in mgr.modules
        assert m2 in mgr.modules

    def test_apply_lock_calls_set_action_enabled(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        lockable = next(iter(LOCKABLE_ACTIONS))
        module, actions = _make_mock_module(action_names=[lockable])
        mgr.add_module(module)

        mgr._apply_lock(True)
        module.ui.set_action_enabled.assert_called_with(lockable, False)

        mgr._apply_lock(False)
        module.ui.set_action_enabled.assert_called_with(lockable, True)

    def test_apply_lock_disables_widget_proxy(self, qtbot):
        """WidgetActionProxy.widget must be disabled, not just the proxy shell."""
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        lockable = next(iter(LOCKABLE_ACTIONS))
        module, actions = _make_mock_module(action_names=[lockable])
        # Attach a mock .widget attribute to simulate WidgetActionProxy
        mock_widget = MagicMock()
        actions[lockable].widget = mock_widget
        mgr.add_module(module)

        mgr._apply_lock(True)
        mock_widget.setEnabled.assert_called_with(False)

        mgr._apply_lock(False)
        mock_widget.setEnabled.assert_called_with(True)

    def test_apply_lock_skips_modules_without_action(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        module, _ = _make_mock_module(action_names=[])  # no lockable actions
        mgr.add_module(module)
        # Should not raise
        mgr._apply_lock(True)

    def test_apply_to_modules_triggers_non_checkable(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        module, actions = _make_mock_module(action_names=['snap'])
        mgr.add_module(module)
        mgr._apply_to_modules('snap', checked=None)
        actions['snap'].trigger.assert_called_once()

    def test_apply_to_modules_triggers_checkable_when_state_differs(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        module, actions = _make_mock_module(action_names=['grab'])
        actions['grab'].isChecked.return_value = False
        mgr.add_module(module)
        mgr._apply_to_modules('grab', checked=True)
        actions['grab'].trigger.assert_called_once()

    def test_apply_to_modules_skips_when_state_matches(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        module, actions = _make_mock_module(action_names=['grab'])
        actions['grab'].isChecked.return_value = True
        mgr.add_module(module)
        mgr._apply_to_modules('grab', checked=True)
        actions['grab'].trigger.assert_not_called()

    def test_apply_to_modules_skips_missing_action(self, qtbot):
        mgr = make_manager(qtbot, cls=ModuleCompactDock)
        module, _ = _make_mock_module(action_names=[])
        mgr.add_module(module)
        # Must not raise
        mgr._apply_to_modules('nonexistent', checked=None)

    def test_a_row_that_is_not_a_module_lines_up_with_the_modules(self, qtbot):
        """A device's row: its name as wide as the modules' names, and theirs as wide as its own"""
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        module, _ = _make_mock_module()
        short = QtWidgets.QLabel('X')
        module.ui.has_action.side_effect = lambda name: name == 'name'
        module.ui.get_action.side_effect = lambda name: MagicMock(widget=short)
        mgr.add_module(module)
        toolbar, long = QtWidgets.QToolBar(), QtWidgets.QLabel('a much longer name')
        mgr.add_widget(toolbar, create_toolbar=False, align={'name': long})
        assert short.width() == long.width() == long.sizeHint().width()
        mgr.remove_widget(toolbar)
        assert short.width() == short.sizeHint().width()  # back to the longest name still there

    def test_a_row_that_is_not_a_module_gets_the_collective_actions_and_the_lock(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        grab = _make_mock_action(checkable=True, checked=False)
        row = MagicMock()
        row.collective_action.side_effect = lambda name: grab if name == 'grab' else None
        toolbar = QtWidgets.QToolBar()
        mgr.add_widget(toolbar, create_toolbar=False, collective=row)
        mgr._apply_to_modules('grab', checked=True)
        grab.trigger.assert_called_once()
        mgr._apply_to_modules('snap')  # it has no snap: nothing
        mgr.toggle_lock(True)
        row.set_locked.assert_called_with(True)
        mgr.remove_widget(toolbar)
        row.set_locked.assert_called_with(False)  # out of the dock, out of its lock

    def test_a_replaced_row_keeps_its_place(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        first, middle, last, new = (QtWidgets.QToolBar(name) for name in ('first', 'middle', 'last', 'new'))
        for toolbar in (first, middle, last):
            mgr.add_widget(toolbar, create_toolbar=False)
        old_row, new_row = MagicMock(), MagicMock()
        mgr._rows[middle].collective = old_row
        mgr.toggle_lock(True)
        mgr.replace_widget(middle, new, collective=new_row)
        assert list(mgr._rows) == [first, new, last]
        assert mgr.main_window.toolBarBreak(new) and mgr.main_window.toolBarBreak(last)  # each on its own line
        assert mgr.main_window.toolBarArea(middle) == Qt.ToolBarArea.NoToolBarArea
        old_row.set_locked.assert_called_with(False)
        new_row.set_locked.assert_called_with(True)

    def test_a_row_added_to_a_locked_dock_is_locked(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        mgr.toggle_lock(True)
        row = MagicMock()
        mgr.add_widget(QtWidgets.QToolBar(), create_toolbar=False, collective=row)
        row.set_locked.assert_called_with(True)


# ── LOCKABLE_ACTIONS completeness ─────────────────────────────────────────────

class TestLockableActions:
    def test_actuator_spinboxes_are_lockable(self):
        for name in ('abs_green', 'abs_red', 'rel_move'):
            assert name in LOCKABLE_ACTIONS

    def test_actuator_buttons_are_lockable(self):
        for name in ('move_abs_green', 'move_abs_red', 'move_rel_plus', 'move_rel_minus'):
            assert name in LOCKABLE_ACTIONS

    def test_the_lock_never_prevents_from_stopping(self):
        assert 'stop' not in LOCKABLE_ACTIONS

    def test_detector_actions_are_lockable(self):
        for name in ('snap', 'grab', 'save_current', 'background_snap', 'background_subtract'):
            assert name in LOCKABLE_ACTIONS


# ── ActuatorCompactDock ───────────────────────────────────────────────────────

class TestActuatorCompactDock:
    def test_has_lock_action(self, qtbot):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        assert mgr.has_action('lock')

    def test_has_position_btn(self, qtbot):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        assert isinstance(mgr._position_btn, QtWidgets.QToolButton)

    def test_has_show_graph_action(self, qtbot):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        assert mgr.has_action('show_graph')

    def test_has_refresh_value_action(self, qtbot):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        assert mgr.has_action('refresh_value')

    def test_show_graph_is_checkable(self, qtbot):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        assert mgr.get_action('show_graph').isCheckable()

    def test_refresh_value_is_checkable(self, qtbot):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        assert mgr.get_action('refresh_value').isCheckable()

    def test_refresh_value_stops_all_while_one_is_refreshing(self, qtbot):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        module, actions = _make_mock_module(action_names=['refresh_value'])
        actions['refresh_value'].isChecked.return_value = True
        mgr.add_module(module)
        assert mgr.is_action_checked('refresh_value')
        mgr.acquisition_button.click()
        actions['refresh_value'].trigger.assert_called_once()

    def test_a_too_narrow_dock_keeps_what_stops_an_actuator(self, qtbot):
        """Once its names are short and its extras folded, its values get narrower, then it has a minimum width"""
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        toolbar, value, stop = QtWidgets.QToolBar(), QtWidgets.QLabel('-'), QtWidgets.QLabel('Stop')
        set_column_width(value, 150, 80)
        for widget in (value, stop):
            toolbar.addWidget(widget)
        row = MagicMock()
        row.collective_action.return_value = None
        mgr.add_widget(toolbar, create_toolbar=False, align={'value': value, 'stop': stop}, collective=row)

        def fit(width):
            mgr.main_window.width = lambda: width  # what the layout would give it
            mgr._fit_rows()

        fit(5000)
        full = toolbar.sizeHint().width()
        assert value.minimumWidth() == 150
        fit(full - 20)
        assert value.minimumWidth() == 130
        fit(10)
        assert value.minimumWidth() == 80 and mgr.main_window.minimumWidth() == full - 70

    def test_show_graph_triggers_apply_to_modules(self, qtbot):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        module, actions = _make_mock_module(action_names=['show_graph'])
        # Global show_graph starts checked=True; triggering it emits checked=False.
        # _apply_to_modules only fires when the module state differs from the target,
        # so the module action must currently be True (≠ False target).
        actions['show_graph'].isChecked.return_value = True
        mgr.add_module(module)
        # Trigger the global show_graph action (currently checked=True → flips to False)
        mgr.get_action('show_graph').trigger()
        actions['show_graph'].trigger.assert_called()


# ── DetectorCompactDock ───────────────────────────────────────────────────────

class TestDetectorCompactDock:
    def test_has_lock_action(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        assert mgr.has_action('lock')

    def test_has_position_btn(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        assert isinstance(mgr._position_btn, QtWidgets.QToolButton)

    def test_has_snap_action(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        assert mgr.has_action('snap')

    def test_has_grab_action(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        assert mgr.has_action('grab')

    def test_has_show_graphs_action(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        assert mgr.has_action('show_graphs')

    def test_snap_is_not_checkable(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        assert not mgr.get_action('snap').isCheckable()

    def test_grab_is_checkable(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        assert mgr.get_action('grab').isCheckable()

    def test_show_graphs_is_checkable(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        assert mgr.get_action('show_graphs').isCheckable()

    def test_snap_triggers_apply_to_modules(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        module, actions = _make_mock_module(action_names=['snap'])
        mgr.add_module(module)
        mgr.get_action('snap').trigger()
        actions['snap'].trigger.assert_called()

    def test_grab_shows_that_a_row_is_grabbing_and_stops_it(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        rows = []
        for name in ('one', 'two'):
            toolbar = QtWidgets.QToolBar()
            grab = toolbar.addAction(name)
            grab.setCheckable(True)
            row = MagicMock()
            row.collective_action.side_effect = lambda action, grab=grab: grab if action == 'grab' else None
            mgr.add_widget(toolbar, create_toolbar=False, align={'name': QtWidgets.QLabel(name)}, collective=row)
            rows.append(grab)
        rows[1].trigger()
        assert mgr.is_action_checked('grab')  # one is enough
        mgr.acquisition_button.click()
        assert not any(grab.isChecked() for grab in rows) and not mgr.is_action_checked('grab')
        mgr.get_action('grab').trigger()
        assert all(grab.isChecked() for grab in rows)

    def test_a_narrow_dock_shortens_the_names_then_folds_the_extras(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        toolbar, name = QtWidgets.QToolBar(), ElidedLabel('a name that is much longer than twelve characters')
        toolbar.addWidget(name)
        row = MagicMock(extras=ToolbarExtras(toolbar))
        row.collective_action.return_value = None
        action = toolbar.addAction('An extra')
        toolbar.removeAction(action)
        row.extras.add_action('extra', action)
        mgr.add_widget(toolbar, create_toolbar=False, align={'name': name}, collective=row)

        def fit(width):
            mgr.main_window.width = lambda: width  # what the layout would give it
            mgr._fit_rows()

        fit(5000)
        full = toolbar.sizeHint().width()
        assert not name.is_elided() and row.extras.is_shown('extra')
        fit(full - 20)
        assert name.maximumWidth() == name.sizeHint().width() - 20 and row.extras.is_shown('extra')
        fit(10)
        assert name.maximumWidth() == name.width_for(12) and not row.extras.is_shown('extra')
        fit(5000)
        assert name.maximumWidth() == name.sizeHint().width() and row.extras.is_shown('extra')

    def test_grab_triggers_apply_to_modules(self, qtbot):
        mgr = make_manager(qtbot, cls=DetectorCompactDock)
        module, actions = _make_mock_module(action_names=['grab'])
        actions['grab'].isChecked.return_value = False
        mgr.add_module(module)
        mgr.get_action('grab').trigger()
        actions['grab'].trigger.assert_called()


class DictConfig(dict):
    """What the rows use of the configuration, not saved"""
    def __call__(self, *path):
        entry = self
        for name in path:
            entry = entry[name]
        return entry

    def __setitem__(self, path, value):
        entry = self
        for name in path[:-1]:
            entry = entry.setdefault(name, {})
        entry.update({path[-1]: value})


class TestCustomizeLayout:
    KIND = RowKind('Mock', 'Mock')

    @pytest.fixture
    def config(self, monkeypatch):
        config = DictConfig()
        monkeypatch.setattr('pymodaq.utils.compact_dock_manager._pymodaq_config', config)
        return config

    def add_row(self, mgr, config, name):
        """A row with a name, settings, Stop, and an extra pinned by default"""
        toolbar = QtWidgets.QToolBar()
        align = {column: QtWidgets.QLabel(text) for column, text in
                 (('name', name), ('settings', 'Settings'), ('stop', 'Stop'))}
        for widget in align.values():
            toolbar.addWidget(widget)
        row = MagicMock(extras=ToolbarExtras(toolbar), row_kind=self.KIND, caption_label=align['name'])
        row.collective_action.return_value = None
        row.extras.add_action('extra', QtGui.QAction('An extra', toolbar))
        remember_pins(row.extras, config, name, self.KIND)
        mgr.add_widget(toolbar, create_toolbar=False, align=align, collective=row)
        return row.extras, align

    def test_the_dock_shows_the_changes_and_keeps_them_once_accepted(self, qtbot, config):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        (one, align), (two, _) = self.add_row(mgr, config, 'one'), self.add_row(mgr, config, 'two')
        window = mgr.customize_layout()
        window._extra_boxes['extra'].click()
        window._column_boxes['settings'].click()
        assert not one.is_pinned('extra') and not two.is_pinned('extra')
        assert align['settings'].maximumWidth() == 0 and align['stop'].maximumWidth() > 0
        assert not window._column_boxes['stop'].isEnabled()
        assert kind_pins(config, 'Mock') == {} and hidden_columns(config, 'actuators') == set()  # not yet
        window.accept()
        assert kind_pins(config, 'Mock') == {'extra': False}
        assert hidden_columns(config, 'actuators') == {'settings'}
        three, _ = self.add_row(mgr, config, 'three')
        assert not three.is_pinned('extra')
        assert make_manager(qtbot, cls=ActuatorCompactDock).hidden_columns == {'settings'}
        assert make_manager(qtbot, cls=DetectorCompactDock).hidden_columns == set()

    def test_cancel_puts_everything_back(self, qtbot, config):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        (one, align), (two, _) = self.add_row(mgr, config, 'one'), self.add_row(mgr, config, 'two')
        two.set_pinned('extra', False)
        window = mgr.customize_layout()
        window._reset_buttons['two'].click()
        assert two.is_pinned('extra')
        window._extra_boxes['extra'].click()
        window._column_boxes['settings'].click()
        window.reject()
        assert one.is_pinned('extra') and not two.is_pinned('extra')
        assert align['settings'].maximumWidth() > 0
        assert kind_pins(config, 'Mock') == {} and hidden_columns(config, 'actuators') == set()

    def test_a_row_with_its_own_pins_keeps_them_until_reset(self, qtbot, config):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        (one, _), (two, _) = self.add_row(mgr, config, 'one'), self.add_row(mgr, config, 'two')
        two.set_pinned('extra', True)
        window = mgr.customize_layout()
        assert list(window._reset_buttons) == ['two']
        window._extra_boxes['extra'].click()
        assert not one.is_pinned('extra') and two.is_pinned('extra')
        window._reset_buttons['two'].click()
        assert not two.is_pinned('extra') and not window._reset_buttons
        window.accept()
        assert config('pymodaq', 'compact_dock', 'pinned', 'two') == {}

    def test_it_opens_at_the_kind_of_the_row(self, qtbot, config):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        self.add_row(mgr, config, 'one')
        self.KIND = RowKind('Other', 'Other')
        extras, _ = self.add_row(mgr, config, 'two')
        extras.customize()
        window = mgr._layout_window
        assert window.kind == 'Other' and list(window._extra_boxes) == ['extra']
        extras_of_the_first = mgr.layout_rows()[0].extras
        extras_of_the_first.customize()
        assert mgr._layout_window is window and window.kind == 'Mock'  # the same window
        window.reject()

    def test_a_row_taken_out_of_the_dock_has_all_its_columns(self, qtbot, config):
        mgr = make_manager(qtbot, cls=ActuatorCompactDock)
        extras, align = self.add_row(mgr, config, 'one')
        mgr.set_hidden_columns({'settings', 'stop'})
        assert mgr.hidden_columns == {'settings'} and align['settings'].maximumWidth() == 0
        mgr.remove_widget(extras.toolbar)
        assert align['settings'].maximumWidth() > 0 and extras.customize is None
