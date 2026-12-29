"""The top of the Experiment dock: the experiment loaded in the Dashboard, and the one to load

Two experiments, kept apart:

- the **loaded** one (:attr:`ExperimentManager.loaded`), the Dashboard's: its name, marked ``*`` while it has
  unsaved changes, **Save**, which saves it (asking its name if it has none yet), its arrow offering **Save as** (the
  Dashboard goes on with the new one) and **Save a copy as** (it stays on this one), and **Reload in the Dashboard**
  (from its file). They are greyed while another experiment is selected, each tooltip saying why;
- the **selected** one, in the selector: the experiment manager's own selection (the same as in its window).
  Selecting changes nothing until **Load**, whose arrow offers **Load without opening** (its instruments left
  closed). Its menu: **New** (an empty experiment, selected), **Edit** (the selected one, in the manager's window,
  where it can be saved under another name) and **Delete** (the selected one, never the loaded one). While it is not
  the loaded one, :attr:`ExperimentBar.preview` shows what it would load.

Each experiment is edited in one place: the loaded one in the dock (the window shows it, its tree disabled), any
other in the window.

The buttons meaning the same as in the manager's window look the same (Load is its Execute). The lists are
painted by the manager (see :meth:`ExperimentManager.entry_state`). A loading asks about unsaved changes first (see
:meth:`ExperimentManager.settle_unsaved_loaded`).
"""
from __future__ import annotations

from qtpy import QtCore, QtGui, QtWidgets

from pymodaq_gui.managers.manager_base import ManagerActions
from pymodaq_gui.qt_utils import follow_toolbar_style
from pymodaq_gui.utils.styling import create_icon

from pymodaq.utils.managers.experiment.experiment_manager import ExperimentManager
from pymodaq.utils.managers.experiment.experiment_preview import ExperimentPreview

__all__ = ['ExperimentBar']

UNSAVED = ' *'


def _confirm_delete(name: str) -> bool:
    answer = QtWidgets.QMessageBox.question(None, 'Delete', f'Delete the experiment {name}? Its file is removed.')
    return answer == QtWidgets.QMessageBox.StandardButton.Yes


class ExperimentBar(QtCore.QObject):
    """The loaded experiment and the selected one, as a toolbar (:attr:`toolbar`) for the Experiment dock, and what the
    selected one would load (:attr:`preview`)

    Parameters
    ----------
    manager : ExperimentManager
        Holds both: the bar only shows them and asks it.
    """

    def __init__(self, manager: ExperimentManager, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.confirm_delete = _confirm_delete  # callable(name) -> bool, replaceable (tests)
        self.tell = manager.tell  # callable(text), replaceable (tests)

        def icon(name: ManagerActions):  # the window's button for the same thing
            return manager.get_action(name).icon()

        self.toolbar = QtWidgets.QToolBar('Experiment')
        follow_toolbar_style(self.toolbar)
        self.loaded_label = QtWidgets.QLabel()
        self.loaded_label.setToolTip('The experiment loaded in the Dashboard (* : unsaved changes)')
        font = self.loaded_label.font()
        font.setBold(True)
        self.loaded_label.setFont(font)
        self.toolbar.addWidget(self.loaded_label)
        self.save_action = QtGui.QAction(icon(ManagerActions.SAVE), 'Save', self.toolbar)
        self.save_as_action = QtGui.QAction(icon(ManagerActions.SAVE_AS), 'Save as...', self.toolbar)
        self.save_copy_action = QtGui.QAction(icon(ManagerActions.SAVE_COPY_AS), 'Save a copy as...', self.toolbar)
        self.save_button = QtWidgets.QToolButton()
        self.save_button.setDefaultAction(self.save_action)
        follow_toolbar_style(self.save_button)
        self.save_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        save_menu = QtWidgets.QMenu(self.save_button)
        save_menu.addActions([self.save_as_action, self.save_copy_action])
        save_menu.setToolTipsVisible(True)
        self.save_button.setMenu(save_menu)
        self.toolbar.addWidget(self.save_button)
        self.reload_action = self.toolbar.addAction(create_icon('restart_alt'), 'Reload in the Dashboard')
        self.reload_action.setIconText('Reload')
        self.reload_action.setToolTip('Load the loaded experiment again, from its file')
        self.toolbar.addSeparator()

        self.selector = manager.get_sync_combo_entry()
        self.selector.setToolTip('The experiment to load: selecting it loads nothing')
        self.selector.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.toolbar.addWidget(self.selector)
        self.load_action = QtGui.QAction(icon(ManagerActions.EXECUTE), 'Load', self.toolbar)
        self.load_action.setToolTip('Load the selected experiment in the Dashboard')
        self.load_closed_action = QtGui.QAction(create_icon('file_open'), 'Load without opening', self.toolbar)
        self.load_closed_action.setToolTip('Load the selected experiment, its instruments left closed')
        self.load_button = QtWidgets.QToolButton()
        self.load_button.setDefaultAction(self.load_action)
        follow_toolbar_style(self.load_button)
        self.load_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        load_menu = QtWidgets.QMenu(self.load_button)
        load_menu.addAction(self.load_closed_action)
        load_menu.setToolTipsVisible(True)
        self.load_button.setMenu(load_menu)
        self.toolbar.addWidget(self.load_button)

        self.menu = QtWidgets.QMenu(self.toolbar)
        self.new_action = self.menu.addAction(icon(ManagerActions.NEW), 'New...')
        self.edit_action = self.menu.addAction(icon(ManagerActions.OPEN), 'Edit...')
        self.delete_action = self.menu.addAction(icon(ManagerActions.DELETE), 'Delete')
        menu_button = QtWidgets.QToolButton()
        menu_button.setText('More')
        menu_button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
        menu_button.setToolTip('New, Edit or Delete an experiment')
        menu_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_button.setMenu(self.menu)
        self.toolbar.addWidget(menu_button)

        # every experiment, to load one at once (the Experiment button's arrow): filled as it opens
        self.load_list_menu = QtWidgets.QMenu('Load', self.toolbar)
        self.load_list_menu.setIcon(icon(ManagerActions.EXECUTE))
        self.load_list_menu.aboutToShow.connect(self._fill_load_list)

        self.preview = ExperimentPreview()

        self.save_action.triggered.connect(lambda: manager.save_loaded())
        self.load_action.triggered.connect(lambda: manager.execute_entry(manager.entry_path_from_name(manager.entry)))
        self.load_closed_action.triggered.connect(lambda: manager.execute_entry(
            manager.entry_path_from_name(manager.entry), open_instruments=False))
        self.reload_action.triggered.connect(self._reload)
        self.new_action.triggered.connect(lambda: self._make(manager.create_entry))
        self.edit_action.triggered.connect(lambda: manager.force_show(True))
        self.save_as_action.triggered.connect(self._save_as)
        self.save_copy_action.triggered.connect(lambda: self._make(manager.save_copy_as))
        self.delete_action.triggered.connect(self._delete)
        manager.loaded_changed.connect(self.refresh)
        manager.selected_changed.connect(self._refresh_selected)
        manager.updated_entry.connect(self._refresh_selected)
        self.refresh()

    def refresh(self, *_args) -> None:
        """Show the loaded experiment as it is now"""
        manager = self.manager
        if manager.loaded is None:
            text = 'No experiment loaded'
        else:
            text = manager.loaded_name or 'Unnamed experiment'
            if manager.has_unsaved_loaded():
                text += UNSAVED
        self.loaded_label.setText(text)
        self.reload_action.setEnabled(manager.loaded_name is not None)
        self._refresh_selected()

    def _refresh_selected(self, *_args) -> None:
        """Show what the selected experiment would load, unless it is the loaded one: the dock shows that one"""
        manager = self.manager
        self._refresh_save()
        loaded = manager.is_loaded_selected
        self.edit_action.setEnabled(not loaded)
        manager.settings_tree.setEnabled(not loaded)
        manager.mainwindow.statusBar().showMessage(
            f'{manager.entry} is loaded in the Dashboard: edit it in its Experiment dock' if loaded else '')
        shown = not loaded and manager.settings is not None
        if shown:
            self.preview.show_experiment(manager.entry, manager.settings)
        self.preview.setVisible(shown)

    def _refresh_save(self) -> None:
        """The Save actions save the loaded experiment: greyed while another one is selected, so that none is saved for
        the other, and their tooltips name it. An experiment without a name yet is not in the list: always saved."""
        manager = self.manager
        name = manager.loaded_name
        unnamed = manager.loaded is not None and name is None
        unsaved = manager.has_unsaved_loaded()
        if manager.loaded is None:
            why = 'No experiment is loaded'
        elif not unnamed and not manager.is_loaded_selected:
            why = (f'This saves {name}, the loaded experiment, and {manager.entry} is selected: select {name} to save '
                   f'it, or edit {manager.entry} with More > Edit...')
        else:
            why = ''
        self.save_action.setEnabled(not why and unsaved)
        self.save_as_action.setEnabled(not why)
        self.save_copy_action.setEnabled(not why and not unnamed)
        self.save_action.setToolTip(why or ('Save the experiment, under a name to give' if unnamed else
                                            f'Save {name}' if unsaved else f'{name} has no unsaved changes'))
        self.save_as_action.setToolTip(why or ('Save the experiment, under a name to give' if unnamed else
                                               f'Save {name} under a new name, and go on with that one'))
        self.save_copy_action.setToolTip(why or ('Save the experiment first: it has no name yet' if unnamed else
                                                 f'Save a copy of {name} under a new name, and stay on {name}'))

    def _save_as(self) -> None:
        if self.manager.loaded_name is None:
            self.manager.save_loaded()  # asks its first name
        else:
            self._make(self.manager.save_as)

    def _fill_load_list(self) -> None:
        self.load_list_menu.clear()
        for name in self.manager.entries:
            self.load_list_menu.addAction(name).triggered.connect(lambda _checked=False, name=name: self._load(name))

    def _load(self, name: str) -> None:
        """Select *name*, then load it"""
        self.manager.entry = name
        self.manager.execute_entry(self.manager.entry_path_from_name(name))

    def _reload(self) -> None:
        if self.manager.loaded_name is not None:
            self.manager.execute_entry(self.manager.entry_path_from_name(self.manager.loaded_name))

    def _make(self, make) -> None:
        """A new experiment file from ``make(name, bypass_dialog=True)``, under a name asked and not taken"""
        name = self.manager.ask_name()
        if not name:
            return
        if name in self.manager.entries:
            self.tell(f'An experiment is already named {name}: choose another name')
            return
        make(name, bypass_dialog=True)

    def _delete(self) -> None:
        name = self.manager.entry
        if name == self.manager.loaded_name:
            self.tell(f'{name} is loaded in the Dashboard: load another one before deleting it')
            return
        if self.confirm_delete(name):
            self.manager.delete_entry(name, bypass_dialog=True)
