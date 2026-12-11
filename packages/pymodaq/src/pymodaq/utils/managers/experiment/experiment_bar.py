"""The top of the Experiment dock: the experiment loaded in the Dashboard, and the one to load

Two experiments, kept apart:

- the **loaded** one (:attr:`ExperimentManager.loaded`), the Dashboard's: its name, marked ``*`` while it has
  unsaved changes, and **Save**, which saves it (asking its name if it has none yet);
- the **selected** one, in the selector: the experiment manager's own selection (the same as in its window).
  Selecting changes nothing until **Load**.

The menu: **New** (an empty experiment, selected), **Copy** (of the selected one), **Delete** (the selected one,
never the loaded one), **Reload** (the loaded one, from its file) and **Load without opening** (the selected one,
its instruments left closed). A loading asks about unsaved changes first (see
:meth:`ExperimentManager.settle_unsaved_loaded`).
"""
from __future__ import annotations

from qtpy import QtCore, QtWidgets

from pymodaq_gui.utils.styling import create_icon

from pymodaq.utils.managers.experiment.experiment_manager import ExperimentManager

__all__ = ['ExperimentBar']

UNSAVED = ' *'


def _confirm_delete(name: str) -> bool:
    answer = QtWidgets.QMessageBox.question(None, 'Delete', f'Delete the experiment {name}? Its file is removed.')
    return answer == QtWidgets.QMessageBox.StandardButton.Yes


def _tell(text: str) -> None:
    QtWidgets.QMessageBox.information(None, 'Experiment', text)


class ExperimentBar(QtCore.QObject):
    """The loaded experiment and the selected one, as a toolbar (:attr:`toolbar`) for the Experiment dock

    Parameters
    ----------
    manager : ExperimentManager
        Holds both: the bar only shows them and asks it.
    """

    def __init__(self, manager: ExperimentManager, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.confirm_delete = _confirm_delete  # callable(name) -> bool, replaceable (tests)
        self.tell = _tell  # callable(text), replaceable (tests)

        self.toolbar = QtWidgets.QToolBar('Experiment')
        self.loaded_label = QtWidgets.QLabel()
        self.loaded_label.setToolTip('The experiment loaded in the Dashboard (* : unsaved changes)')
        font = self.loaded_label.font()
        font.setBold(True)
        self.loaded_label.setFont(font)
        self.toolbar.addWidget(self.loaded_label)
        self.save_action = self.toolbar.addAction(create_icon('save'), 'Save')
        self.save_action.setToolTip('Save the loaded experiment')
        self.toolbar.addSeparator()

        self.selector = manager.get_sync_combo_entry()
        self.selector.setToolTip('The experiment to load: selecting it loads nothing')
        self.selector.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.toolbar.addWidget(self.selector)
        self.load_action = self.toolbar.addAction(create_icon('file_open'), 'Load')
        self.load_action.setToolTip('Load the selected experiment in the Dashboard')

        self.menu = QtWidgets.QMenu(self.toolbar)
        self.new_action = self.menu.addAction(create_icon('add_notes'), 'New...')
        self.copy_action = self.menu.addAction(create_icon('file_copy'), 'Copy...')
        self.delete_action = self.menu.addAction(create_icon('remove'), 'Delete')
        self.menu.addSeparator()
        self.reload_action = self.menu.addAction(create_icon('refresh'), 'Reload')
        self.reload_action.setToolTip('Load the loaded experiment again, from its file')
        self.load_closed_action = self.menu.addAction(create_icon('file_open'), 'Load without opening')
        self.load_closed_action.setToolTip('Load the selected experiment, its instruments left closed')
        self.menu.setToolTipsVisible(True)
        menu_button = QtWidgets.QToolButton()
        menu_button.setText('More')
        menu_button.setIcon(create_icon('expand'))
        menu_button.setToolTip('New, Copy, Delete, Reload, Load without opening')
        menu_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_button.setMenu(self.menu)
        self.toolbar.addWidget(menu_button)

        self.save_action.triggered.connect(lambda: manager.save_loaded())
        self.load_action.triggered.connect(lambda: manager.execute_entry(manager.entry_path_from_name(manager.entry)))
        self.load_closed_action.triggered.connect(lambda: manager.execute_entry(
            manager.entry_path_from_name(manager.entry), open_instruments=False))
        self.reload_action.triggered.connect(self._reload)
        self.new_action.triggered.connect(lambda: self._make(manager.create_entry))
        self.copy_action.triggered.connect(lambda: self._make(manager.copy_entry))
        self.delete_action.triggered.connect(self._delete)
        manager.loaded_changed.connect(self.refresh)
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
        self.save_action.setEnabled(manager.has_unsaved_loaded())
        self.reload_action.setEnabled(manager.loaded_name is not None)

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
