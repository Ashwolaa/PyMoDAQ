import os
from collections import OrderedDict
import numpy as np

from qtpy import QtWidgets, QtCore
import pytest
from pytest import fixture, approx
import qt_themes
from pymodaq.utils.compact_dock_manager import LOCKABLE_ACTIONS
from pymodaq.control_modules import daq_move as daqmv
from pymodaq.control_modules.daq_move import DAQ_Move
from pymodaq.control_modules.move_utility_classes import HW_SETTINGS_KEY as ACTUATOR_SETTINGS_KEY
from pymodaq.control_modules.utils import ControlModule
from pymodaq.control_modules.thread_commands import ControlToHardwareMove

from pymodaq_data import Q_
from pymodaq_utils.config import GlobalConfig

from pymodaq.utils.data import DataActuator

config = GlobalConfig()
config_viewer = config['pymodaq', 'viewer']


@fixture
def init_qt(qtbot):
    return qtbot


@fixture
def ini_daq_move_without_ui(init_qt):
    qtbot = init_qt
    prog = DAQ_Move()
    return prog, qtbot


@fixture
def ini_daq_move_ui(init_qt):
    qtbot = init_qt
    widget = QtWidgets.QWidget()
    qtbot.addWidget(widget)
    qt_themes.set_theme(theme=config('gui', 'style', 'theme')[0],
                        style=config('gui', 'style', 'style')[0])

    prog = DAQ_Move(widget)
    widget.show()
    yield prog, qtbot, widget
    prog.quit_fun()
    widget.close()


class TestMantatoryAttributes:
    def test_methods(self, ini_daq_move_without_ui):
        actuator, qtbot = ini_daq_move_without_ui
        assert 'units' in actuator.__dir__()
        assert hasattr(actuator, 'title')


class TestMethods:
    def test_overriden(self):
        assert ControlModule.stop_grab != DAQ_Move.stop_grab
        assert ControlModule.grab != DAQ_Move.grab
        assert ControlModule.quit_fun != DAQ_Move.quit_fun
        assert ControlModule.init_hardware != DAQ_Move.init_hardware


class TestDAQMove:
    def test_an_exception_of_the_plugin_while_moving_fails_the_move(self, ini_daq_move_without_ui, monkeypatch):
        """The exception is shown as an error of the module and the move is announced as failed, not done"""
        daq_move, qtbot = ini_daq_move_without_ui
        daq_move.actuator = 'Mock'
        plugin_class = daqmv.find_actuator_class_from_name('Mock')

        def refuse(self, value):
            raise ValueError('refused')
        monkeypatch.setattr(plugin_class, 'move_abs', refuse)
        with qtbot.waitSignal(daq_move.init_signal, timeout=10000):
            daq_move.init_hardware(True)
        done = []
        daq_move.move_done_signal.connect(done.append)

        with qtbot.waitSignal(daq_move.move_failed_signal, timeout=5000) as blocker:
            daq_move.move_abs(DataActuator(daq_move.title, data=3.))

        assert blocker.args[0] == daq_move.title
        assert 'refused' in blocker.args[1]
        assert done == []
        assert daq_move._in_error  # the status LED stays in error: the move_failed status does not clear it
        daq_move.quit_fun()

    def test_current_value_gets_the_title_as_origin(self, ini_daq_move_without_ui):
        """Reading current_value when its origin is empty sets the origin (it used to recurse for ever)"""
        daq_move, qtbot = ini_daq_move_without_ui
        daq_move._current_value.origin = ''

        assert daq_move.current_value.origin == daq_move.title

    def test_a_failed_move_keeps_the_error_of_the_ui(self, ini_daq_move_ui, monkeypatch):
        """The UI is not busy anymore after a failed move, but its status LED stays in error"""
        daq_move, qtbot, widget = ini_daq_move_ui
        daq_move.actuator = 'Mock'
        plugin_class = daqmv.find_actuator_class_from_name('Mock')

        def refuse(self, value):
            raise ValueError('refused')
        monkeypatch.setattr(plugin_class, 'move_abs', refuse)
        with qtbot.waitSignal(daq_move.init_signal, timeout=10000):
            daq_move.init_hardware_ui(True)

        with qtbot.waitSignal(daq_move.move_failed_signal, timeout=5000):
            daq_move.move_abs(DataActuator(daq_move.title, data=3.))

        assert daq_move.ui.move_done
        assert daq_move.ui._in_error
        daq_move.quit_fun()

    def test_buttons_send_one_command(self, ini_daq_move_ui):
        """Changing the actuator rebuilds the UI: buttons must not end up connected twice"""
        daq_move, qtbot, widget = ini_daq_move_ui
        daq_move.actuator = 'Mock'
        with qtbot.waitSignal(daq_move.init_signal, timeout=10000):
            daq_move.init_hardware_ui(True)

        commands = []
        daq_move.command_hardware.connect(lambda cmd: commands.append(cmd.command))
        ui = daq_move.ui
        ui.abs_value_sb_bis.setValue(5.)
        for button, command in ((ui.find_home_pb, ControlToHardwareMove.MOVE_HOME),
                                (ui.move_abs_pb, ControlToHardwareMove.MOVE_ABS),
                                (ui.move_rel_plus_pb, ControlToHardwareMove.MOVE_REL),
                                (ui.move_rel_minus_pb, ControlToHardwareMove.MOVE_REL),
                                (ui.stop_pb, ControlToHardwareMove.STOP_MOTION)):
            commands.clear()
            button.click()
            qtbot.wait(200)
            assert commands.count(command) == 1
        daq_move.quit_fun()

    def test_plugin_sets_default_values(self, ini_daq_move_ui):
        """The plugin can change the red, green and relative values of the UI with set_default_values"""
        daq_move, qtbot, widget = ini_daq_move_ui
        daq_move.actuator = 'Mock'
        with qtbot.waitSignal(daq_move.init_signal, timeout=10000):
            daq_move.init_hardware_ui(True)

        plugin = daq_move.controller_and_thread.thread._hardwares[daq_move.title].plugin
        red_value, green_value, relative_value = -3., 7., 0.25
        plugin.set_default_values(red=red_value, green=green_value, relative=relative_value)
        qtbot.wait(200)

        assert daq_move.settings['main_settings', 'default_value_red'] == red_value
        assert daq_move.settings['main_settings', 'default_value_green'] == green_value
        assert daq_move.settings['main_settings', 'default_value_relative'] == relative_value
        # the UI shows the values in its own unit
        assert daq_move.ui.abs_value_sb_red.value() == approx(Q_(red_value, daq_move.units).m_as(daq_move.ui._unit))
        assert daq_move.ui.abs_value_sb_green.value() == approx(Q_(green_value, daq_move.units).m_as(daq_move.ui._unit))
        daq_move.quit_fun()

    def test_data_emit(self, ini_daq_move_ui):
        daq_move, qtbot, widget = ini_daq_move_ui
        daq_move.actuator = 'Mock'

        with qtbot.waitSignal(daq_move.init_signal, timeout=10000) as blocker:
            daq_move.init_hardware_ui(True)
        assert blocker.args[0] is True

        POSITION = 34.5
        TIMEOUT = int(2 * daq_move.settings[ACTUATOR_SETTINGS_KEY, 'tau'])
        with qtbot.waitSignal(daq_move.move_done_signal, timeout=TIMEOUT) as blocker:
            with qtbot.waitSignal(daq_move.current_value_signal, timeout=1000) as val_blocker:
                daq_move.move_abs(POSITION)
        assert isinstance(val_blocker.args[0], DataActuator)
        assert val_blocker.args[0].name == daq_move.title

        data = blocker.args[0]
        assert isinstance(data, DataActuator)

        assert data.value() == pytest.approx(POSITION,
                                             abs=daq_move.settings[ACTUATOR_SETTINGS_KEY, 'epsilon'])
        assert data.name == daq_move.title

        daq_move.quit_fun()
        leco = getattr(daq_move, '_leco_client', None)
        if leco is not None:
            thread = getattr(leco, 'thread', None)
            if thread is not None:
                thread.join(timeout=5.0)
        QtWidgets.QApplication.processEvents()

    def test_axis_change_reads_the_position_of_the_new_axis(self, ini_daq_move_ui):
        """The position of the new axis is asked after the axis was sent to the plugin thread, without a move

        The hardware thread is not started: the commands are recorded where the module emits them (a real thread
        sends a Parameter through a signal, and PySide6 6.11 aborts at random when its wrapper is deleted there).
        """
        daq_move, qtbot, widget = ini_daq_move_ui
        daq_move.actuator = 'Mock'
        sent = []
        daq_move._update_settings_signal.connect(lambda change: sent.append(('update', change['param'].name())))
        daq_move.command_hardware.connect(lambda cmd: sent.append((cmd.command,)))
        second_axis = daq_move.axis_names[1]

        daq_move.axis_name = second_axis  # not initialized: nothing to read
        assert ('update', 'axis') in sent
        assert (ControlToHardwareMove.GET_ACTUATOR_VALUE,) not in sent

        sent.clear()
        daq_move._controller_and_thread.initialized = True
        try:
            daq_move.axis_name = daq_move.axis_names[0]
        finally:
            daq_move._controller_and_thread.initialized = False
        assert sent == [('update', 'axis'), (ControlToHardwareMove.GET_ACTUATOR_VALUE,)]

    def test_axis_management(self, ini_daq_move_ui):
        daq_move, qtbot, widget = ini_daq_move_ui
        daq_move.actuator = 'Mock'
        pass


def test_continuous_save_toolbar_group(ini_daq_move_ui):
    """DAQ_Move gets the same Continuous Save toolbar group as DAQ_Viewer, in one slot"""
    daq_move, qtbot, widget = ini_daq_move_ui
    ui = daq_move.ui

    button = next(child for child in ui.toolbar.findChildren(QtWidgets.QToolButton)
                  if child.defaultAction() is ui.get_action('continuous_save'))
    assert [action.text() for action in button.menu().actions()] == ['New file', 'Browse file']
    assert ui.get_action('continuous_save').isCheckable()


class TestActuatorSelection:
    @staticmethod
    def menu_tree(menu):
        """The menu as nested lists: the name of an action, or {submenu: [...]}"""
        tree = []
        for action in menu.actions():
            if action.menu() is not None:
                tree.append({action.text(): TestActuatorSelection.menu_tree(action.menu())})
            else:
                tree.append(action.text())
        return tree

    def test_actuators_are_grouped_in_the_menu_as_the_add_menus(self, ini_daq_move_ui):
        actuator, qtbot, widget = ini_daq_move_ui
        ui = actuator.ui
        ui.actuators = ['PI', 'BSPiezoMirror', 'CookbookDll', 'TCPServer', 'Mock']

        assert self.menu_tree(ui.actuator_selector.menu) == [
            {'Remote': ['TCPServer']},
            {'Mock': ['BSPiezoMirror', 'Mock', {'Cookbook': ['CookbookDll']}]},
            {'Plugin': ['PI']},
        ]
        assert sorted(ui.actuators) == ['BSPiezoMirror', 'CookbookDll', 'Mock', 'PI', 'TCPServer']

    def test_the_first_actuator_is_selected_and_shown_by_its_name(self, ini_daq_move_ui):
        actuator, qtbot, widget = ini_daq_move_ui
        ui = actuator.ui
        ui.actuators = ['PI', 'CookbookDll']
        assert ui.actuator == 'CookbookDll'  # the first one of the groups, as the menu shows them
        assert ui.actuator_selector.text() == 'CookbookDll'

    def test_choosing_an_actuator_is_sent_to_the_module(self, ini_daq_move_ui):
        actuator, qtbot, widget = ini_daq_move_ui
        ui = actuator.ui
        ui.actuators = ['PI', 'CookbookDll']
        with qtbot.waitSignal(ui.command_sig, timeout=1000) as blocker:
            ui.actuator = 'PI'
        assert blocker.args[0].attribute == 'PI'

    def test_a_click_in_the_menu_chooses_the_actuator(self, ini_daq_move_ui):
        actuator, qtbot, widget = ini_daq_move_ui
        ui = actuator.ui
        ui.actuators = ['PI', 'CookbookDll']
        plugin_menu = next(action.menu() for action in ui.actuator_selector.menu.actions()
                           if action.text() == 'Plugin')
        with qtbot.waitSignal(ui.command_sig, timeout=1000) as blocker:
            plugin_menu.actions()[0].trigger()
        assert blocker.args[0].attribute == 'PI'
        assert ui.actuator == 'PI'


class TestToolbar:
    """What each type of UI has on the toolbar, in the columns of the compact docks"""
    COLUMNS = {'name', 'source', 'connect', 'settings', 'value', 'setpoint', 'slider', 'stop', 'acquire', 'graph',
               'second_setpoint', 'relative_move'}

    @fixture
    def ui(self, ini_daq_move_ui):
        ui = ini_daq_move_ui[0].ui
        ui.set_module_look(True)
        return ui

    @staticmethod
    def use(ui, ui_type):
        ui.cleanup_ui()
        ui.set_ui_type(ui_type)

    @staticmethod
    def buttons(widget):
        return [button.defaultAction() for button in widget.findChildren(QtWidgets.QToolButton)]

    def test_one_setpoint_the_others_are_extras(self, ui):
        self.use(ui, 'Simple')
        assert ui._setpoint_cell.isAncestorOf(ui.abs_value_sb)
        assert self.buttons(ui._setpoint_cell) == [ui.get_action('move_abs_green')]
        assert ui.extras.keys() == ['second_setpoint', 'relative_move', 'controls', 'save']
        assert not ui.extras.is_pinned('relative_move')
        self.use(ui, 'Binary')  # its two positions
        assert self.buttons(ui._setpoint_cell) == [ui.get_action('move_abs_green'), ui.get_action('move_abs_red')]
        assert ui.extras.keys() == ['controls', 'save']
        self.use(ui, 'Relative')
        assert ui._setpoint_cell.isAncestorOf(ui.rel_value_sb_bis)
        assert self.buttons(ui._setpoint_cell) == [ui.get_action('move_rel_minus'), ui.get_action('move_rel_plus')]
        assert ui.extras.keys() == ['controls', 'save', 'reset_value']
        self.use(ui, 'Simple')  # its spinboxes are used again
        ui.abs_value_sb.setValue(2.)
        ui.abs_value_sb_2.setValue(3.)
        assert (ui.abs_value_sb.value(), ui.abs_value_sb_2.value()) == (2., 3.)

    @pytest.mark.parametrize('ui_type', ['Simple', 'Binary', 'Relative'])
    def test_the_columns_are_the_same_for_all_types(self, ui, ui_type):
        self.use(ui, ui_type)
        assert set(ui.alignment) == self.COLUMNS
        shown = ui.alignment['acquire'] is ui.acquisition_button
        assert shown == (ui_type != 'Relative')  # blank otherwise
        assert ui.get_action('get_value').isVisible() == ui.get_action('refresh_value').isVisible() == shown

    def test_the_order_of_the_toolbar(self, ui):
        """What the actuator is, what runs it, its value and all its setpoints, then the rest"""
        self.use(ui, 'Simple')
        places = [ui.toolbar.widgetForAction(action) for action in ui.toolbar.actions()]
        columns = ('source', 'name', 'connect', 'settings', 'stop', 'acquire', 'value', 'setpoint', 'second_setpoint',
                   'relative_move', 'graph')
        order = [places.index(ui.alignment[column]) for column in columns]
        assert order == sorted(order) and order[0] == 0
        assert ui.alignment['second_setpoint'].isAncestorOf(ui.abs_value_sb_2)

    def test_a_relative_move_is_sent_once_whichever_the_type(self, ui):
        sent = []
        for ui_type in ('Simple', 'Relative', 'Simple'):
            self.use(ui, ui_type)
        ui.rel_value_sb_bis.setValue(2.)
        assert ui.rel_value_sb.value() == 2.  # the same increment in the controls
        ui.actuator_init = True
        ui.command_sig.connect(lambda command: sent.append(command.command))
        ui.get_action('move_rel_minus').trigger()
        assert sent == ['move_rel']
        ui.rel_value_sb.setValue(4.)
        assert ui.rel_value_sb_bis.value() == 4.

    def test_snap_and_grab_are_one_button(self, ui):
        sent = []
        ui.command_sig.connect(lambda command: sent.append((command.command, command.attribute)))
        ui.actuator_init = True
        ui.acquisition_button.set_mode('snap')
        ui.acquisition_button.click()
        assert sent == [('get_value', None)]
        ui.get_action('refresh_value').trigger()
        ui.acquisition_button.click()  # stops what is running, whatever its mode
        assert sent[1:] == [('loop_get_value', True), ('loop_get_value', False)]

    def test_the_source_button_replaces_the_selector_in_a_dock(self, ui):
        assert not ui.get_action('actuators_combo').action.isVisible() and ui._source_place.isVisible()
        assert ui.source_button.toolTip().startswith(ui.actuator)
        menu = ui.source_button.menu()
        menu.aboutToShow.emit()
        assert menu.actions()[0].text() == f'Actuator: {ui.actuator}' and menu.actions()[0].isEnabled()
        ui.set_module_look(False)
        assert ui.get_action('actuators_combo').action.isVisible() and not ui._source_place.isVisible()

    ORDERS = {'Simple': ('move_abs_green', 'move_abs_red', 'move_rel_plus', 'move_rel_minus', 'abs_green', 'rel_move',
                         'get_value'),
              'Relative': ('move_rel_plus', 'move_rel_minus', 'rel_move', 'reset_value')}

    @staticmethod
    def enabled(ui, names):
        """The different states of what the user clicks"""
        actions = [ui.get_action(name) for name in names]
        return {action.widget.isEnabled() if hasattr(action, 'widget') else action.isEnabled() for action in actions}

    @pytest.mark.parametrize('ui_type', ['Simple', 'Relative'])
    def test_a_closed_actuator_cannot_be_moved(self, ui, ui_type):
        self.use(ui, ui_type)
        assert self.enabled(ui, self.ORDERS[ui_type]) == {False}
        ui.actuator_init = True
        assert self.enabled(ui, self.ORDERS[ui_type]) == {True}
        ui.actuator_init = False
        assert self.enabled(ui, self.ORDERS[ui_type]) == {False}

    def test_the_lock_of_its_dock_holds_whatever_happens(self, ui):
        self.use(ui, 'Simple')
        orders = self.ORDERS['Simple']
        ui.lock_in_dock(True, LOCKABLE_ACTIONS)
        ui.lock_in_dock(False)
        assert self.enabled(ui, orders) == {False}  # still closed
        ui.lock_in_dock(True, LOCKABLE_ACTIONS)
        ui.actuator_init = True
        assert self.enabled(ui, orders) == {False} and ui.get_action('stop').isEnabled()
        ui.lock_user_actions(True)  # a scan, meanwhile
        ui.lock_user_actions(False)
        assert self.enabled(ui, orders) == {False}
        ui.lock_user_actions(True)
        ui.lock_in_dock(False)
        assert self.enabled(ui, orders) == {False}  # the scan is not finished
        ui.lock_user_actions(False)
        assert self.enabled(ui, orders) == {True}

    def test_the_lock_of_its_dock_leaves_stop(self, ui):
        ui.lock_panel(True)
        assert not ui.move_abs_pb.isEnabledTo(ui.control_widget) and ui.stop_pb.isEnabledTo(ui.control_widget)
        ui.lock_panel(False)
        assert ui.move_abs_pb.isEnabledTo(ui.control_widget)
