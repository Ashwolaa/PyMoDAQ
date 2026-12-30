from importlib import import_module
from pathlib import Path
from typing import Iterable, Union, TYPE_CHECKING
import numpy as np
from qtpy import QtCore, QtWidgets, QtGui
import qt_themes

from pymodaq_gui.managers.action_manager import QAction
from pymodaq_gui.utils.custom_app import CustomApp
from pymodaq_gui.utils import Dock
from pymodaq_gui.utils.widgets import MultistateLED, StatusPalette, Status
from pymodaq_gui.utils.widgets.label import ElidedLabelWithFont
from pymodaq_gui.utils.styling import create_font, create_icon, ThemeColor
from pymodaq_gui.plotting.utils.plot_utils import DetachablePanel
from pymodaq_gui.utils.widgets.widget_with_label_title import WidgetWithLabelTitle
from pymodaq_utils.enums import StrEnum
from pymodaq_utils.utils import ThreadCommand
from pymodaq_utils.config import GlobalConfig as Config

from pymodaq.control_modules.kind_icons import ThemeFollower
from pymodaq.control_modules.row_fitting import Row, RowFitter
from pymodaq.control_modules.thread_commands import UiToMainSaving


if TYPE_CHECKING:
    from pymodaq_gui.managers.action_group import ActionGroupButton
    from pymodaq.control_modules.utils import ControlModule

config = Config()


class LedState(StrEnum):
    """States of the status LED of the control modules (see :meth:`ControlModuleUI.update_status_led`)"""
    UNINITIALIZED = 'uninitialized'
    IDLE = 'idle'
    BUSY = 'busy'  # moving for an actuator, grabbing for a detector
    ERROR = 'error'


class ControlModuleUI(CustomApp):
    """ Base Class for ControlModules UIs

    Attributes
    ----------
    command_sig: Signal[Threadcommand]
        This signal is emitted whenever some actions done by the user has to be
        applied on the main module. Possible commands are:
        See specific implementation

    See Also
    --------
    pymodaq.control_modules.daq_move_ui.ui_base.DAQMoveUI
    pymodaq.control_modules.daq_viewer_ui.ui_base.DAQ_Viewer_UI
    """
    command_sig = QtCore.Signal(ThreadCommand)
    source_clicked = QtCore.Signal()  # its source button: the Dashboard shows where the module comes from

    # Common icon name for initialization action
    INIT_ICON = 'cable'
    MODULE_KIND = 'module'  # as its source menu calls it
    CONTINUOUS_SAVE_TIP = 'Toggle continuous saving'
    # Actions that only display information: they stay enabled while the module is locked
    LOCK_EXEMPT = ('name', 'status_led', 'status', 'current')

    def __init__(self, app: 'ControlModule', parent, title, settings_dock: Dock = None,):
        super().__init__(parent, title=title)
        self._app = app
        self.settings_dock: Dock = settings_dock
        self.config = config
        self._ini_state = False
        self._in_error = False
        self._locked = False
        self._locked_states: dict[str, bool] = {}
        self._dock_locked: frozenset[str] = frozenset()  # see lock_in_dock
        self._dock_states: dict[str, bool] = {}
        self.status_led: MultistateLED = None
        self._fitter: RowFitter = None  # see _fit_toolbar

        self._settings_widget = WidgetWithLabelTitle(self.title, closable=True, attachable=True,
                                                     expand_subwidget=True)
        self._settings_widget.sig_close.connect(lambda: self.show_settings(False))
        self._settings_widget.closeEvent = lambda event: self.set_action_checked('show_settings', False)
        self._settings_panel = DetachablePanel(
            self._settings_widget, self.settings_dock, f'{self.title} settings',
            detached=self.config('pymodaq', 'control_modules', 'settings_as_popup'),
            layout_config_path=('pymodaq', 'control_modules', 'settings_dock_layout'),
            is_shown=lambda: self.is_action_checked('show_settings'))

    @property
    def app(self) -> 'ControlModule':
        return self._app

    def quit_fun(self) -> bool:
        res = super().quit_fun()

        return res

    def add_setting_tree(self, tree):
        self._settings_widget.insert_widget(tree)

    # ---- Common action setup methods ----

    def _setup_name_widget(self, toolbar: QtWidgets.QToolBar = None) -> None:
        """Add the module name label to the toolbar

        Parameters
        ----------
        toolbar: QToolBar
            The toolbar to add the widget to. If None, uses default toolbar.

        """
        self.add_widget('name', ElidedLabelWithFont(f'{self.title}', font_name="Tahoma",
                                                    font_size=14, isbold=True, isitalic=True),
                        toolbar=toolbar)

    # ---- Source button ----

    def _setup_source_button(self, selector: str, toolbar: QtWidgets.QToolBar = None) -> None:
        """Add the compact stand-in for the *selector* (its action name) among the rows of a dock, see
        :meth:`set_module_look`"""
        self._selector_name = selector
        self.source_button = QtWidgets.QToolButton()
        self.source_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.source_button.clicked.connect(self.source_clicked)
        menu = QtWidgets.QMenu(self.source_button)
        menu.aboutToShow.connect(self._fill_source_menu)
        self.source_button.setMenu(menu)
        # not one of the actions of the module: neither the lock nor a closed module disables it
        self._source_place = (toolbar or self.toolbar).addWidget(self.source_button)
        self._source_place.setVisible(False)
        self._show_source()
        ThemeFollower(self.source_button, self._show_source)

    def _source_icon(self) -> QtGui.QIcon:
        """The icon of the source button: what the selected instrument reads or sets"""
        raise NotImplementedError

    def _source_name(self) -> str:
        """The selected instrument, as the selector shows it"""
        raise NotImplementedError

    def _source_menu(self) -> QtWidgets.QMenu:
        """The menu of the selector"""
        raise NotImplementedError

    def _show_source(self, *_) -> None:
        """The source button stands for the selected instrument: an icon, its name as tooltip"""
        self.source_button.setIcon(self._source_icon())
        self.source_button.setToolTip(f'{self._source_name()}\nShow it in the Experiment dock')
        if self._fitter is not None:
            self._fitter.align_later()  # the selector is not as wide

    def _fill_source_menu(self) -> None:
        menu = self.source_button.menu()
        menu.clear()
        ini = self.init_action
        change = menu.addMenu(self._source_menu())
        change.setText(f'{self.MODULE_KIND.capitalize()}: {self._source_name()}')
        # not while it is initialized or locked. The selector does not tell: Qt disables it as it is hidden
        change.setEnabled(ini.isEnabled() and not ini.isChecked() and not self._ini_state)
        menu.addSeparator()
        entry = menu.addAction(ini.icon(), f'{"Close" if ini.isChecked() else "Initialize"} the {self.MODULE_KIND}')
        entry.setEnabled(ini.isEnabled())
        entry.triggered.connect(lambda *_: ini.trigger())
        if self.has_action('remove'):  # added by the Dashboard
            menu.addAction(self.get_action('remove'))

    def set_module_look(self, on: bool) -> None:
        """Among the rows of a compact dock (*on*), the instrument is chosen in the menu of an icon, the source button,
        instead of with the selector showing its full name"""
        if self._fitter is not None:
            self._fitter.set_active(not on)  # the dock fits it, with its other rows
        self._source_place.setVisible(on)
        self.set_action_visible(self._selector_name, not on)

    def _fit_toolbar(self) -> None:
        """Make the toolbar of a module on its own fit its width, as a row of a dock does (see
        :func:`~pymodaq.control_modules.row_fitting.fit_rows`): to be called once it has its actions, by a UI having
        ``alignment`` and ``extras``"""
        toolbar = self.toolbar
        self._fitter = RowFitter(
            toolbar, lambda: [Row(toolbar, self.alignment, self.extras)], set_minimum=False,
            can_fit=lambda: toolbar.orientation() == QtCore.Qt.Orientation.Horizontal and not toolbar.isFloating())

    def lock_in_dock(self, locked: bool, names: Iterable[str] = ()) -> None:
        """The lock of the dock showing the module: disable its actions *names* and its panel (:meth:`lock_panel`)

        It is independent of :meth:`lock_user_actions`: an action is enabled once neither holds it. The state of an
        action, as it was or as requested while locked (:meth:`set_action_enabled`), is applied on unlock: locking then
        unlocking the dock never enables those of a closed module, nor does initializing one in a locked dock.
        """
        if locked == bool(self._dock_locked):
            return
        if locked:
            states = {name: self._action_enabled(name) for name in names if self.has_action(name)}
            self._dock_locked = frozenset(names)
        else:
            states, self._dock_states = self._dock_states, {}
            self._dock_locked = frozenset()
        for name, state in states.items():
            if self.has_action(name):  # an actuator of another type may have been selected
                self.set_action_enabled(name, state)
        self.lock_panel(locked)

    def set_action_enabled(self, action_name: Union[str, Iterable[str]], enabled: bool = True) -> None:
        """Enable or disable an action, or several. Held by the lock of its dock, it is only once unlocked"""
        if not isinstance(action_name, str):
            for name in action_name:
                self.set_action_enabled(name, enabled)
            return
        if action_name in self._dock_locked:
            self._dock_states[action_name] = enabled
            enabled = False
        super().set_action_enabled(action_name, enabled)

    def lock_panel(self, locked: bool) -> None:
        """The lock of the dock showing the module: disable what is not on its toolbar and acts on the instrument, except
        what stops it. Nothing by default"""

    def set_init_color(self, color: QtGui.QColor):
        self.get_action('name').widget.set_color(color)

    def _setup_status_led(self) -> MultistateLED:
        """Create the status LED, with the colors of the :class:`~pymodaq_gui.utils.widgets.StatusPalette`

        Grey when not initialized, green when idle, blue when busy (see :meth:`_is_busy`), orange in error.
        """
        self.status_led = MultistateLED(
            states=[
                (LedState.UNINITIALIZED, StatusPalette.color(Status.OFF)),
                (LedState.IDLE,          StatusPalette.color(Status.IDLE)),
                (LedState.BUSY,          StatusPalette.color(Status.RUNNING)),
                (LedState.ERROR,         StatusPalette.color(Status.ERROR)),
            ],
            readonly=True,
        )
        return self.status_led

    def _is_busy(self) -> bool:
        """bool: True when the module is working (to be overridden: an actuator moving, a detector grabbing)"""
        return False

    def update_status_led(self, *_) -> None:
        """Show the state of the module: error, not initialized, busy or idle"""
        if self.status_led is None:
            return
        if self._in_error:
            state = LedState.ERROR
        elif not self._ini_state:
            state = LedState.UNINITIALIZED
        elif self._is_busy():
            state = LedState.BUSY
        else:
            state = LedState.IDLE
        self.status_led.set_state(state)

    def set_error_state(self, in_error: bool, message: str = '') -> None:
        """Show that the module is in error after an exception of its plugin

        The status LED turns to ``ERROR`` (orange) with the error as tooltip, and goes back to what the module is
        doing (not initialized, idle or busy) when the error is cleared.

        Parameters
        ----------
        in_error: bool
            True when the plugin raised an exception, False when the module is back to normal
        message: str
            The error to show to the user
        """
        self._in_error = in_error
        self.update_status_led()
        if self.status_led is not None:
            self.status_led.setToolTip(message if in_error else '')

    def _setup_init_action(self, toolbar: QtWidgets.QToolBar = None,
                           action_name: str = 'init',
                           display_name: str = 'Initialize',
                           tip: str = 'Connect to selected module') -> None:
        """Add the initialization action to the toolbar

        Parameters
        ----------
        toolbar: QToolBar
            The toolbar to add the action to. If None, uses default toolbar.
        action_name: str
            The internal name for the action (e.g., 'ini_actuator', 'ini_detector')
        display_name: str
            The display name for the action
        tip: str
            Tooltip text
        """
        self._init_action_name = action_name
        self.add_action(action_name, display_name, self.INIT_ICON, checkable=True,
                        tip=tip, icon_color=ThemeColor.RED,
                        icon_checked_color=ThemeColor.GREEN,
                        toolbar=toolbar)

    @property
    def init_action(self) -> QAction:
        return self.get_action(self._init_action_name)

    def _setup_settings_action(self, toolbar: QtWidgets.QToolBar = None) -> None:
        """Add the show settings action to the toolbar

        Parameters
        ----------
        toolbar: QToolBar
            The toolbar to add the action to. If None, uses default toolbar.
        """
        self.add_action('show_settings', 'Show Settings', 'settings', "Show Settings",
                        checkable=True, icon_checked_color=ThemeColor.GREEN,
                        toolbar=toolbar)

    def _setup_saving_actions(self, toolbar: QtWidgets.QToolBar = None,
                              extra_actions: Iterable[dict] = ()) -> 'ActionGroupButton':
        """Add the Continuous Save toolbar group.

        The button face toggles continuous saving; its dropdown holds ``extra_actions``
        (add_action specs, e.g. a one-shot save) followed by New file / Browse file. Returns the button.
        """
        return self.add_action_group(
            'continuous_save', 'Continuous Save', 'save', checkable=True,
            tip=self.CONTINUOUS_SAVE_TIP, icon_checked_color=ThemeColor.GREEN,
            toolbar=toolbar,
            secondary_actions=[
                *extra_actions,
                # Same icons H5Manager uses for these actions elsewhere in the app
                {'short_name': 'new_file', 'name': 'New file', 'icon_name': 'add_circle',
                 'tip': 'Start a fresh file for continuous saving'},
                {'short_name': 'browse_file', 'name': 'Browse file', 'icon_name': 'folder_data',
                 'tip': 'Open the current continuous-save file in an H5Browser'},
            ])

    def set_continuous_save_state(self, active: bool, pathname: str = '') -> None:
        """Reflect the continuous-saving state on its toolbar button, including when it
        was changed from code rather than by clicking it."""
        if not self.has_action('continuous_save'):
            return
        action = self.get_action('continuous_save')
        if action.isChecked() != active:
            self.set_action_checked('continuous_save', active)
        action.setToolTip(f'{self.CONTINUOUS_SAVE_TIP} (current file: {pathname})'
                          if active and pathname else self.CONTINUOUS_SAVE_TIP)

    def update_init_icon(self, initialized: bool, action_name: str = 'init', failed: bool = False) -> None:
        """Update the initialization action icon based on state

        Parameters
        ----------
        initialized: bool
            Whether the module is initialized
        action_name: str
            The name of the init action
        failed: bool
            True after an initialization that failed: the icon is orange instead of red
        """
        if self.has_action(action_name):
            color = self.get_theme().green if initialized else (self.get_theme().orange if failed
                                                                else self.get_theme().red)
            self.get_action(action_name).set_icon(self.INIT_ICON, color)

    @property
    def user_actions_locked(self) -> bool:
        """True while the controls are locked (see :meth:`lock_user_actions`)"""
        return self._locked

    def lock_user_actions(self, locked: bool = True) -> None:
        """Lock or unlock the user controls, for instance while a scan is running.

        Only the actions listed in `LOCK_EXEMPT` (module name, status LED, current value, status bar)
        stay enabled: they only display information. The enabled state of every other action is saved
        when locking and restored when unlocking; changes requested through :meth:`enable_actions`
        while locked are kept and applied on unlock.

        Parameters
        ----------
        locked: bool
            True to lock the controls, False to restore them.
        """
        if locked == self._locked:
            return
        if locked:
            self._locked_states = {name: self._action_enabled(name) for name in self.actions_names
                                   if name not in self.LOCK_EXEMPT}
            self._locked = True
            for name in self._locked_states:
                self.set_action_enabled(name, False)
        else:
            self._locked = False
            states, self._locked_states = self._locked_states, {}
            for name, state in states.items():
                self.set_action_enabled(name, state)
        self._on_lock_changed(locked)

    def _action_enabled(self, name: str) -> bool:
        """Enabled state of an action, as set by set_action_enabled: for widget actions, the one of the widget; for one
        held by the lock of the dock, the one it will have once unlocked"""
        if name in self._dock_states:
            return self._dock_states[name]
        action = self.get_action(name)
        return action.widget.isEnabled() if hasattr(action, 'widget') else action.isEnabled()

    def _on_lock_changed(self, locked: bool) -> None:
        """Hook for subclasses controlling widgets that are not actions"""

    def enable_actions(self, status=True, all_except=()):
        """Enable or disable all toolbar actions, optionally excluding some.

        While the module is locked, the requested state is only recorded and applied on unlock.

        Parameters
        ----------
        status: bool
            True to enable, False to disable.
        all_except: tuple of str
            Action names to leave unchanged.
        """
        for action in self.actions_names:
            if action in all_except:
                continue
            if self._locked and action in self._locked_states:
                self._locked_states[action] = status
            elif not (self._locked and action in self.LOCK_EXEMPT and not status):
                self.set_action_enabled(action, status)

    def _show_settings(self, show: bool = True):
        """Slot connected to the show_settings action."""
        self._settings_panel.show(show)

    def show_settings(self, show=True):
        """Programmatically show/hide the settings widget. API entry."""
        if self.is_action_checked('show_settings') != show:
            self.get_action('show_settings').trigger()

    def _connect_common_actions(self):
        """Connect actions that are common to all control module UIs.

        Connects `show_settings` → `_show_settings` and the init action → `send_init`.
        Subclasses should call this at the start of their `connect_things()`.
        """
        if 'show_settings' in self.actions_names:
            self.connect_action('show_settings', self._show_settings)
        if hasattr(self, '_init_action_name') and self._init_action_name in self.actions_names:
            self.connect_action(self._init_action_name, self.send_init)
        if self.has_action('continuous_save'):
            self.connect_action('continuous_save', lambda checked: self.command_sig.emit(
                ThreadCommand(UiToMainSaving.DO_SAVE, checked)))
            self.connect_action('new_file', lambda: self.command_sig.emit(
                ThreadCommand(UiToMainSaving.SAVE_NEW)))
            self.connect_action('browse_file', lambda: self.command_sig.emit(
                ThreadCommand(UiToMainSaving.OPEN)))

    def close(self):
        """Close and clean up the settings widget. Subclasses should call super().close()."""
        self._settings_panel.close()
        self.delete_actions()

    def do_init(self, do_init=True):
        """Programmatically press the Init button
        API entry
        Parameters
        ----------
        do_init: bool
            will fire the Init button depending on the argument value and the button check state
        """
        raise NotImplementedError

    def send_init(self, checked: bool):
        """Should be implemented to send to the main app the fact that someone (un)checked init."""
        raise NotImplementedError



def register_uis(parent_module_name: str = 'pymodaq.control_modules.daq_move_ui'):
    uis = []
    try:
        module = import_module(f'{parent_module_name}.uis')

        path = Path(module.__path__[0])

        for file in path.iterdir():
            if file.is_file() and 'py' in file.suffix and file.stem != '__init__':
                try:
                    uis.append(import_module(f'.{file.stem}', module.__name__))
                except (ModuleNotFoundError, Exception) as e:
                    pass
    except ModuleNotFoundError:
        pass
    finally:
        return uis
