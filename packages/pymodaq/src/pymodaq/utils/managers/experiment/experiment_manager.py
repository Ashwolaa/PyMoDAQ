from contextlib import contextmanager
from typing import Iterable, Iterator, Union, TYPE_CHECKING

from pymodaq.control_modules.enums import DAQTypesEnum

from pathlib import Path
import shutil
import tempfile
import weakref
import sys

from qtpy import QtCore, QtGui, QtWidgets

from pymodaq_gui.parameter.utils import clear_parameter_tree, iter_children_params
from pymodaq_utils.logger import set_logger, get_module_name
from pymodaq_utils.warnings import deprecation_msg
from pymodaq_gui.messenger import dialog
from pymodaq_gui.utils.styling import ThemeColor, create_color
from pymodaq_utils.enums import StrEnum

from pymodaq_gui.parameter import Parameter
from pymodaq_gui.parameter import ioxml

from pymodaq.utils.config import (get_set_experiment_path, get_set_overshoot_path, get_set_state_path,
                                  get_set_remote_path, get_set_roi_manager_path)
from pymodaq_gui.config import get_set_layout_path
from pymodaq_gui.managers.manager_base import ManagerBase
from pymodaq.utils.dashboard_mixin import DashboardMixin
from pymodaq.utils.managers.modules.utils import ModuleType
from pymodaq.utils.managers.modules.loader import PluginInfo, ModuleLoader
from pymodaq_utils.categorizing import find_last_index

from pymodaq.control_modules.utils import ControllerStatus
from pymodaq.utils.daq_utils import copy_experiment
from pymodaq.utils.managers.experiment import utils  # noqa , to register groupemove and groupdet Parameters
from pymodaq.utils.managers.experiment.devices import (DEVICE_GROUP, DEVICE_GROUP_PARAM, add_device_entry,
                                                      device_entry_of, devices_from_experiment,
                                                      ensure_device_group)
from pymodaq.control_modules.daq_move import DAQ_Move
from pymodaq.control_modules.daq_viewer import DAQ_Viewer
if TYPE_CHECKING:
    from pymodaq.dashboard import DashBoard


logger = set_logger(get_module_name(__file__))


class EntryState(StrEnum):
    """How an experiment of the lists differs from its file (shown for the loaded one, and the one edited in the
    manager's window)"""
    SAVED = 'saved'  # as in its file
    SETTINGS = 'settings'  # changed, the same instruments: loading its file would open the same ones
    INSTRUMENTS = 'instruments'  # instruments added, removed or swapped: its file would load others


# no red, orange or yellow: a change is not a fault. Magenta, as the Load/Execute button: its file would load others
ENTRY_LOOKS = {EntryState.SAVED: (ThemeColor.GREEN, 'as in its file'),
               EntryState.SETTINGS: (ThemeColor.BLUE, 'unsaved changes of settings'),
               EntryState.INSTRUMENTS: (ThemeColor.MAGENTA, 'unsaved changes: instruments added or removed')}


def legacy_detail_params(settings: Parameter, title: str) -> list[dict]:
    """What the experiment *settings* says of the legacy module titled *title*: a parameter dict for each leaf of
    its entry's Info and Controller groups, with its ``detail_path`` in the entry (``('controller', 'axis')``...),
    read-only where the entry's is (its plugin, its dimension); none if it has no entry"""
    names = [child.name() for child in settings.children()]
    for group in (ModuleType.Actuator.value, ModuleType.Detector.value):
        if group not in names:
            continue
        for entry in settings.child(group).children():
            if entry['name'] != title:
                continue
            shown = []
            for part in ('info', 'controller'):
                if part not in [child.name() for child in entry.children()]:
                    continue
                for leaf in iter_children_params(entry.child(part), []):
                    if leaf.hasChildren() or leaf.type() == 'group':
                        continue
                    detail = {'title': leaf.title(), 'type': leaf.type(), 'value': leaf.value(),
                              'readonly': leaf.opts.get('readonly', False),
                              'detail_path': tuple(entry.childPath(leaf))}
                    if 'limits' in leaf.opts:
                        detail['limits'] = leaf.opts['limits']
                    shown.append(detail)
            return shown
    return []


def legacy_details(settings: Parameter, title: str) -> list[tuple[str, object]]:
    """``(title, value)`` of each of :func:`legacy_detail_params` (an axis by its name)"""
    shown = []
    for detail in legacy_detail_params(settings, title):
        value, limits = detail['value'], detail.get('limits')
        if isinstance(limits, dict):  # an axis: its name, not its index
            value = next((name for name, index in limits.items() if index == value), value)
        shown.append((detail['title'], value))
    return shown


def _instruments(settings: Parameter) -> list[tuple]:
    """The instruments of an experiment, in order: (group, name, type) of each module and device"""
    found = []
    names = [child.name() for child in settings.children()]
    for group in (ModuleType.Actuator.value, ModuleType.Detector.value, DEVICE_GROUP):
        if group not in names:
            continue
        for child in settings.child(group).children():
            try:
                found.append((group, child['name'], child['info', 'type']))
            except Exception:  # not an instrument entry
                found.append((group, child.name(), None))
    return found

# check if experiment directory exists on the drive
experiment_path = get_set_experiment_path()


def _ask_name() -> str | None:
    name, ok = QtWidgets.QInputDialog.getText(None, 'Experiment', 'Experiment name:',
                                              QtWidgets.QLineEdit.EchoMode.Normal)
    return name if ok and name else None


def _ask_unsaved_loaded(name: str | None, action: str) -> str:
    """Save / Discard / Cancel the unsaved changes of the loaded experiment *name* before *action*"""
    buttons = QtWidgets.QMessageBox.StandardButton
    answer = QtWidgets.QMessageBox.question(
        None, 'Unsaved experiment',
        f'The experiment {name or "(not named yet)"} has unsaved changes.\nSave them before {action}?',
        buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save)
    return {buttons.Save: 'save', buttons.Discard: 'discard'}.get(answer, 'cancel')


def _tell(text: str) -> None:
    QtWidgets.QMessageBox.information(None, 'Experiment', text)


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


@contextmanager
def replaced_by_copies(pairs: Iterable[tuple[Path, Path]]) -> Iterator[None]:
    """All or nothing: the second path of each pair (a file or a folder) replaced by a copy of the first, or removed if
    the first does not exist

    The former ones are given back if a copy, a replacement or what is done in the context fails. Meanwhile they wait
    in a folder made for this beside them, so that only names change; if one cannot be given back, it is left there, and
    the log says where.
    """
    steps: list[tuple[Path, Path]] = []  # (path, the folder where its replacement and the former one wait)
    placed: list[Path] = []
    done = False
    try:
        for origin, path in pairs:
            if origin.exists() and path.exists() and origin.samefile(path):
                continue  # 'foo' and 'Foo' where the file system ignores the case: its own copy
            waiting = Path(tempfile.mkdtemp(prefix=f'.replacing_{path.name}_', dir=path.parent))
            steps.append((path, waiting))
            if origin.exists():
                (shutil.copytree if origin.is_dir() else shutil.copy2)(origin, waiting.joinpath('new'))
        for path, waiting in steps:  # nothing was touched so far
            if path.exists():
                path.rename(waiting.joinpath('former'))
            if waiting.joinpath('new').exists():
                waiting.joinpath('new').rename(path)
                placed.append(path)
        yield
        done = True
    finally:
        for path, waiting in steps:
            former = waiting.joinpath('former')
            if not done:
                try:
                    if path in placed:  # aside, not removed: what cannot be removed does not stop the former one
                        path.rename(waiting.joinpath('new'))
                    if former.exists() or former.is_symlink():  # a relative link points nowhere from there
                        former.rename(path)
                except OSError:
                    logger.exception(f'{path} could not be given back: it is in {former}')
                    continue
            _remove(waiting)


class ExperimentManager(DashboardMixin, ManagerBase):
    """The experiments: the one selected in its list, shown in its window, and the one loaded in the Dashboard

    The loaded experiment (:attr:`loaded`) is a tree of its own, where the Dashboard writes back what the user
    changes (ticks, devices added or removed). It is saved with :meth:`save_loaded` only. Selecting it in the list
    shows that same tree: the window and the Dashboard never edit two copies of it.
    """

    loaded_changed = QtCore.Signal()  # the loaded experiment was replaced, changed or saved
    loaded_renamed = QtCore.Signal(str, str)  # (former name, new one): saved under another name, nothing reloaded
    selected_changed = QtCore.Signal()  # another experiment was selected, or the selected one edited in the window

    # class defaults: the base class's __init__ already selects an entry (see _update_entry)
    _loaded: Parameter | None = None
    _loaded_name: str | None = None
    _loading: Parameter | None = None  # the tree being loaded, the loaded one once the loading is done
    _reading_file = False  # a loading reads its file, even for the loaded experiment
    _saved: bytes | None = None  # the loaded experiment's file, as this manager writes it once read
    ask_name = staticmethod(_ask_name)  # callable() -> name or None, replaceable (tests)
    # callable(name, action) -> 'save', 'discard' or 'cancel', replaceable (tests)
    ask_unsaved_loaded = staticmethod(_ask_unsaved_loaded)
    _open_instruments = True  # False for a loading without opening the instruments
    _shown_entry: str | None = None  # the experiment whose tree is shown: the selected one, once it is read
    tell = staticmethod(_tell)  # callable(text), replaceable (tests)
    _painted: list | None = None  # the lists synced to this manager, painted after the experiments' states
    _watched: Parameter | None = None  # the selected tree, not the loaded one: its edits are painted

    params_act = [{'title': 'Actuators:', 'name': ModuleType.Actuator.value, 'type': 'groupmove'}]
    params_det = [{'title': 'Detectors:', 'name': ModuleType.Detector.value, 'type': 'groupdet'}]

    params_device = [DEVICE_GROUP_PARAM]

    params = params_act + params_det + params_device

    entry_type = 'experiment'
    entry_extension ='.xml'
    icon_name = 'experiment'

    def __init__(self,
                 dashboard: 'DashBoard' = None):

        super().__init__(dashboard=dashboard)
        self.loaded_changed.connect(self._paint_entries)
        self._paint_entries()
        self.actuators_modules: list[DAQ_Move] = []
        self.detector_modules: list[DAQ_Viewer] = []
        self.loader: ModuleLoader = None
        self.is_loaded = False  # False as well during a loading and after a failed one
        self.load_attempted = False  # False only at startup: distinguishes a failed first load from no load yet

    ### Reimplemented Methods ####################################################
    def list_managed_entries_path(self, **kwargs_to_entry_folder) -> list[Path]:
        """Should return a list of Path objects representing managed entries.

        Example:
        --------
        [path for path in get_set_experiment_path().iterdir() if path.suffix == self.entry_extension]
        """
        entry_path = self.get_entry_folder(**kwargs_to_entry_folder)
        if not entry_path.exists():
            entry_path.mkdir(parents=True)
        if not entry_path.joinpath(f'default{self.entry_extension}').exists():
            copy_experiment()
            self.update_entry()
        return [path for path in entry_path.iterdir() if path.suffix == self.entry_extension]

    @staticmethod
    def _empty_experiment() -> Parameter:
        return Parameter.create(title='Experiment', name='Preset', type='group', children=ExperimentManager.params)

    def do_things_for_new_creation(self):
        # a new tree, not the current one emptied: the current one may be the loaded experiment
        self.settings = self._empty_experiment()

    def save_entries(self, entry_path: Path = None, settings: Parameter | None = None):
        """ Particular implementation to save entries for this inherited Manager

        An empty Devices group is left out of the file: an experiment without devices is saved as before they
        existed, so it does not look modified once loaded (see :func:`ensure_device_group`).

        Parameters
        ----------
        entry_path : Path, optional
            The file; by default the selected experiment's.
        settings : Parameter, optional
            The experiment to save; by default the selected one.
        """

        if entry_path is None:
            entry_path = self.entry_filepath

        settings = self.settings if settings is None else settings
        xml_elt = ioxml.walk_parameters_to_xml(param=settings)
        devices = xml_elt.find(DEVICE_GROUP)
        if devices is not None and len(devices) == 0:
            xml_elt.remove(devices)
        ioxml.element_to_xml_file(xml_elt, entry_path)
        if (settings is self._loaded and self._loaded_name is not None
                and Path(entry_path).parent == self.get_entry_folder()
                and self._is_loaded_name(Path(entry_path).stem)):
            self._saved = Path(entry_path).read_bytes()  # saved from the window too: the same tree
            self.loaded_changed.emit()

    def _as_written(self, settings: Parameter) -> bytes:
        """*settings* as :meth:`save_entries` writes them"""
        with tempfile.TemporaryDirectory() as folder:
            snapshot = Path(folder).joinpath(f'snapshot{self.entry_extension}')
            self.save_entries(snapshot, settings=settings)
            return snapshot.read_bytes()

    def _file_as_written(self, name: str) -> bytes | None:
        """The file of the experiment *name*, read and written again: a file written by another version (or by
        hand) is not a change"""
        path = self.entry_path_from_name(name)
        if not path.is_file():
            return None
        settings = self.create_parameter(path)
        ensure_device_group(settings)
        return self._as_written(settings)

    # ── The loaded experiment ────────────────────────────────────────────────

    @property
    def loaded(self) -> Parameter | None:
        """The experiment loaded in the Dashboard, with its unsaved changes; None before any loading"""
        return self._loaded

    @property
    def loaded_name(self) -> str | None:
        """The name of the loaded experiment; None if nothing is loaded or it has not been named yet"""
        return self._loaded_name

    def set_loaded(self, settings: Parameter | None, name: str | None) -> None:
        """Make *settings* the loaded experiment, named *name* (None: not named yet)"""
        if self._loaded is not None:
            try:
                self._loaded.sigTreeStateChanged.disconnect(self._emit_loaded_changed)
            except (TypeError, RuntimeError):
                pass
        self._loaded = settings
        self._loaded_name = name if settings is not None else None
        self._saved = self._file_as_written(name) if settings is not None and name is not None else None
        if settings is not None:
            ensure_device_group(settings)
            settings.sigTreeStateChanged.connect(self._emit_loaded_changed)
            if self.is_loaded_selected and self._settings is not settings:  # selected again while it was loading
                self.settings = settings  # one tree, not a second one read from its file
        self.loaded_changed.emit()

    def set_settings(self, settings) -> None:
        """As the base class, but the loaded experiment is shown as is, not copied: one tree, two views"""
        self._set_settings(settings)
        if self._watched is not None:
            try:
                self._watched.sigTreeStateChanged.disconnect(self._on_selected_edited)
            except (TypeError, RuntimeError):
                pass
        self._watched = self._settings if self._settings is not self._loaded else None
        if self._watched is not None:  # the loaded one is painted through loaded_changed
            self._watched.sigTreeStateChanged.connect(self._on_selected_edited)
        self._on_selected_edited()

    def _on_selected_edited(self, *_args) -> None:
        self._paint_entries()
        self.selected_changed.emit()

    def _set_settings(self, settings) -> None:
        if settings is None or settings is not self._loaded:
            super().set_settings(settings)
            return
        if self._settings is not None:
            try:
                self.disconnect_tree()
            except TypeError:
                pass
        self._settings = settings
        with self.tree_batch_update():
            clear_parameter_tree(self.tree)  # the old items no longer follow the old parameters
            self.tree.setParameters(self._settings, showTop=False)
        self.connect_tree()
        self._hide_loaded_devices()

    def _hide_loaded_devices(self) -> None:
        """The loaded experiment's devices are not shown in this window: the Experiment dock shows and edits them,
        with the Dashboard (rows shown, their names, connection settings...); an edit here would not reach it.

        Hidden in this window's tree only, not with the group's ``visible`` option: options are saved in the file.
        """
        for item in list(self._settings.child(DEVICE_GROUP).items):
            try:
                if item.treeWidget() is self.tree:
                    item.setHidden(True)
            except RuntimeError:  # an item of a view since gone: listed until the garbage collector frees it
                pass

    # ── The lists: the state of each experiment ──────────────────────────────

    def entry_state(self, name: str) -> EntryState | None:
        """How the experiment *name* differs from its file: shown for the loaded one, and for the selected one
        while edited in the window; None for the others (and the selected one unchanged)"""
        if self._loaded is not None and name == self._loaded_name:
            tree, saved = self._loaded, self._saved
        elif name == self.entry and self._settings is not None and self._settings is not self._loaded:
            tree, saved = self._settings, self._file_as_written(name)
        else:
            return None
        if saved is not None and self._as_written(tree) == saved:
            return EntryState.SAVED if tree is self._loaded else None
        path = self.entry_path_from_name(name)
        if not path.is_file():
            return EntryState.INSTRUMENTS
        written = self.create_parameter(path)
        ensure_device_group(written)
        return EntryState.INSTRUMENTS if _instruments(tree) != _instruments(written) else EntryState.SETTINGS

    def sync_entries_with(self, combo) -> None:
        """As the base class, and the experiments in *combo* are painted after their states"""
        super().sync_entries_with(combo)
        if self._painted is None:
            self._painted = []
        self._painted.append(combo)
        # the slots hold the manager weakly: PySide6 hides the slots a combo holds from the garbage collector, so a
        # lambda capturing self made a cycle (manager -> combo -> lambda -> manager) that kept the manager, and its
        # whole Dashboard, alive
        manager = weakref.ref(self)

        def paint(*_args, combo=combo):
            if (alive := manager()) is not None:
                alive._paint(combo)

        def paint_current(*_args, combo=combo):
            if (alive := manager()) is not None:
                alive._paint_current(combo)

        combo.items_changed.connect(paint)
        combo.currentIndexChanged.connect(paint_current)
        self._paint(combo)

    def _paint_entries(self, *_args) -> None:
        for combo in list(self._painted or []):
            try:
                self._paint(combo)
            except RuntimeError:  # its widget is gone
                self._painted.remove(combo)

    def _paint(self, combo) -> None:
        """The loaded experiment in bold; its text coloured for an experiment differing from its file, or the
        loaded one as in its file (see :class:`EntryState`), in the list and in the closed box"""
        try:
            loaded = self._loaded_name if self._loaded is not None else None
            states = {name: self.entry_state(name) for name in {loaded, self.entry} if name is not None}
        except Exception:  # still being built
            return
        roles = QtCore.Qt.ItemDataRole
        for index in range(combo.count()):
            name = combo.itemText(index)
            state = states.get(name)
            if name == loaded:
                font = QtGui.QFont(combo.font())
                font.setBold(True)
                combo.setItemData(index, font, roles.FontRole)
            else:
                combo.setItemData(index, None, roles.FontRole)
            if state is None:
                combo.setItemData(index, None, roles.ForegroundRole)
                combo.setItemData(index, 'Loaded in the Dashboard' if name == loaded else None, roles.ToolTipRole)
                continue
            color, text = ENTRY_LOOKS[state]
            combo.setItemData(index, QtGui.QBrush(create_color(color)), roles.ForegroundRole)
            where = 'Loaded in the Dashboard' if name == loaded else 'Edited in the window'
            combo.setItemData(index, f'{where}: {text}', roles.ToolTipRole)
        self._paint_current(combo)

    @staticmethod
    def _paint_current(combo) -> None:
        """The closed box shows its current experiment as the list does; the list keeps the theme's own"""
        roles = QtCore.Qt.ItemDataRole
        view = combo.view()
        plain = QtWidgets.QApplication.palette(view)
        for role in (QtGui.QPalette.ColorRole.ButtonText, QtGui.QPalette.ColorRole.Text):
            plain.setColor(role, plain.color(role))  # set, not inherited from the box: unmarked names stay plain
        view.setPalette(plain)
        view.setFont(QtWidgets.QApplication.font(view))
        index = combo.currentIndex()
        brush = combo.itemData(index, roles.ForegroundRole) if index >= 0 else None
        font = combo.itemData(index, roles.FontRole) if index >= 0 else None
        palette = QtWidgets.QApplication.palette(combo)
        if brush is not None:
            for role in (QtGui.QPalette.ColorRole.ButtonText, QtGui.QPalette.ColorRole.Text):
                palette.setColor(role, brush.color())
        combo.setPalette(palette)
        combo.setFont(font if font is not None else QtWidgets.QApplication.font(combo))

    def _emit_loaded_changed(self, *_args) -> None:
        self.loaded_changed.emit()

    def _start_unnamed(self) -> Parameter:
        """The loaded experiment, a new unnamed one if nothing is loaded"""
        if self._loaded is None:
            self.set_loaded(self._empty_experiment(), None)
        return self._loaded

    def has_unsaved_loaded(self) -> bool:
        """Whether the loaded experiment differs from its file (an unnamed one always does)"""
        if self._loaded is None:
            return False
        if self._loaded_name is None or self._saved is None:
            return True
        return self._as_written(self._loaded) != self._saved

    def save_loaded(self) -> bool:
        """Save the loaded experiment in its file, asking its name if it has none

        Returns False if nothing is loaded or no name was given.
        """
        if self._loaded is None:
            return False
        name = self._loaded_name
        if name is None:
            name = self.ask_name()
            if not name:
                return False
        new = name not in self.entries
        if self._loaded_name is None:  # named now: the Dashboard's experiment (its layouts, its states) is this one
            self._applied_entry_name = name
        self._loaded_name = name
        self.save_entries(self.entry_path_from_name(name), settings=self._loaded)  # updates _saved
        if new:
            self.entries_sync.append_to_list('items', name)
            self.update_action_list()
        return True

    @property
    def is_loaded_selected(self) -> bool:
        """Whether the selected experiment is the loaded one"""
        return self._loaded is not None and self.entry == self._loaded_name

    def _is_loaded_name(self, name: str) -> bool:
        """Whether *name* is the loaded experiment's, or names its file ('foo' for 'Foo' on Windows)"""
        return self._loaded is not None and self._loaded_name is not None and self._is_same_file(name, self._loaded_name)

    def has_unsaved_shown(self) -> bool:
        """Whether the experiment shown in the window was edited there and not saved (not the loaded one, whose changes
        are the Dashboard's: see :meth:`has_unsaved_loaded`)"""
        name = self._shown_entry
        if name is None or self._settings is None or self._settings is self._loaded:
            return False
        saved = self._file_as_written(name)
        return saved is not None and self._as_written(self._settings) != saved

    def settle_unsaved_shown(self, action: str, interactive: bool = True) -> str:
        """What to do with the edits not saved of the experiment shown in the window, before *action* drops them: asked
        as for the loaded one (see :meth:`settle_unsaved_loaded`, and its answers)"""
        if not self.has_unsaved_shown():
            return 'none'
        name = self._shown_entry
        if not interactive:
            logger.warning(f'The unsaved changes of the experiment {name} were discarded ({action})')
            return 'discarded'
        answer = self.ask_unsaved_loaded(name, action)
        if answer == 'save':
            self.save_entries(self.entry_path_from_name(name))
            return 'saved'
        return 'discarded' if answer == 'discard' else 'cancel'

    def update_entry(self, entry: Union[str, Path] = None, **kwargs):
        """As the base class; leaving an experiment edited in the window asks about its unsaved changes first, and a
        Cancel stays on it. A loading asked already (see :meth:`_execute_from_path`)."""
        name = Path(entry).stem if isinstance(entry, Path) else (entry or self.entry)
        if (not self._updating_entry and not self._reading_file and name != self._shown_entry
                and self.settle_unsaved_shown(f'selecting {name}') == 'cancel'):
            self._updating_entry = True  # the selection goes back, the tree shown stays
            try:
                self.entry = self._shown_entry
            finally:
                self._updating_entry = False
            # the list just used ignores the synchronisation until its own change is done
            QtCore.QTimer.singleShot(0, self._show_selected_in_lists)
            return
        super().update_entry(entry, **kwargs)

    def _show_selected_in_lists(self) -> None:
        """Every list on the selected experiment, after a selection that was cancelled"""
        for combo in list(self._painted or []):
            try:
                with QtCore.QSignalBlocker(combo):
                    combo.setCurrentText(self.entry)
                self._paint_current(combo)
            except RuntimeError:  # its widget is gone
                self._painted.remove(combo)

    def create_entry(self, entry: str = None, bypass_dialog=False):
        if self.settle_unsaved_shown('making a new one') == 'cancel':
            return
        shown, self._shown_entry = self._shown_entry, None  # settled; its tree is replaced by the new one's
        super().create_entry(entry, bypass_dialog=bypass_dialog)
        if self._shown_entry is None:  # no name given: the selected one is shown again, not the new empty tree
            self.update_entry(shown)

    def _confirm_overwrite(self, entry_path: Path, bypass_dialog: bool) -> bool:
        """As the base class, but no other experiment is saved over the loaded one"""
        if self._settings is not self._loaded and self._is_loaded_name(entry_path.stem):
            self.tell(f'{entry_path.stem} is loaded in the Dashboard: choose another name')
            return False
        return super()._confirm_overwrite(entry_path, bypass_dialog)

    def _add_entry(self, entry: str, select: bool) -> None:
        """As the base class. The loaded experiment saved as *entry* is that one from now on: the Dashboard keeps its
        instruments as they are, under the new name (see :attr:`loaded_renamed`)"""
        renamed = select and self._loaded is not None and self._settings is self._loaded  # not a new one: another tree
        former = self._loaded_name
        if renamed:
            self._loaded_name = self._applied_entry_name = entry
            self._saved = self.entry_path_from_name(entry).read_bytes()
        elif select:
            self._shown_entry = None  # its edits are in the new one: not lost, nothing to ask
        super()._add_entry(entry, select)
        if renamed:
            self.loaded_changed.emit()
            self.loaded_renamed.emit(former, entry)

    def delete_entry(self, entry: str = None, bypass_dialog=False):
        """As the base class, but never the loaded experiment"""
        name = self.entry if entry is None else entry
        if self._is_loaded_name(name):
            self.tell(f'{name} is loaded in the Dashboard: load another one before deleting it')
            return
        super().delete_entry(entry, bypass_dialog=bypass_dialog)

    def settle_unsaved_loaded(self, action: str, interactive: bool = True) -> str:
        """What to do with the unsaved changes of the loaded experiment before *action* (a loading, quitting)

        Asks Save / Discard / Cancel. Not *interactive* (a scripted or remote loading): discards, and logs it.

        Returns
        -------
        str
            ``'none'``: nothing unsaved; ``'saved'`` or ``'discarded'``; ``'cancel'``: *action* is not to be done
            (cancelled, or the save was).
        """
        if not self.has_unsaved_loaded():
            return 'none'
        if not interactive:
            logger.warning(f'The unsaved changes of the experiment {self._loaded_name} were discarded ({action})')
            return 'discarded'
        answer = self.ask_unsaved_loaded(self._loaded_name, action)
        if answer == 'save':
            return 'saved' if self.save_loaded() else 'cancel'
        return 'discarded' if answer == 'discard' else 'cancel'

    def add_device_entry(self, device: str, title: str, controller_id: int) -> None:
        """Write a device the user added in the loaded experiment (a new unnamed one if nothing is loaded)

        Parameters
        ----------
        device : str
            Its discovery name.
        title : str
            Its title, unique in the experiment.
        controller_id : int
            Tells apart two devices of the same class.
        """
        add_device_entry(self._start_unnamed().child(DEVICE_GROUP), device, title, controller_id)

    def add_legacy_entry(self, info: PluginInfo) -> None:
        """Write a legacy module the user added in the Dashboard in the loaded experiment (a new unnamed one if
        nothing is loaded), as the Add of its group would, filled with what the module was created with"""
        from pymodaq.utils.managers.experiment.utils import legacy_entry
        group = self._start_unnamed().child(info.type.value)
        index = find_last_index(group.children(), info.type.value, format_string='02.0f')
        group.addChild(legacy_entry(info, f'{info.type.value}{index}'))

    def _legacy_entry_of(self, title: str) -> Parameter | None:
        """The entry of the legacy module titled *title* in the loaded experiment, if any"""
        if self._loaded is None:
            return None
        for group in (ModuleType.Actuator.value, ModuleType.Detector.value):
            if group not in [child.name() for child in self._loaded.children()]:
                continue
            for entry in self._loaded.child(group).children():
                if entry['name'] == title:
                    return entry
        return None

    def set_legacy_plugin(self, title: str, class_name: str, daq_type=None) -> None:
        """The legacy module titled *title* now uses the plugin *class_name* (of dimension *daq_type*, a detector):
        its entry in the loaded experiment follows, keeping its name, controller ID and Master or Slave (the
        plugin's default axis and display, as a new entry of that plugin)"""
        from pymodaq.utils.managers.experiment.utils import legacy_entry
        entry = self._legacy_entry_of(title)
        if entry is None:
            return
        info_names = [child.name() for child in entry.child('info').children()]
        same_dim = daq_type is None or ('dim' in info_names and entry['info', 'dim'] == daq_type.name)
        if entry['info', 'type'] == class_name and same_dim:
            return
        group = entry.parent()
        info = PluginInfo(id=entry['controller', 'controller_ID'], name=title, class_name=class_name,
                          type=ModuleType(group.name()), settings=None,
                          is_master=entry['controller', 'controller_status'] == ControllerStatus.MASTER.value,
                          do_init=entry['info', 'init'], ui=None, daq_type=daq_type)
        position = group.children().index(entry)
        name = entry.name()
        entry.remove()
        group.insertChild(position, legacy_entry(info, name))

    def set_legacy_detail(self, title: str, path: tuple[str, ...], value) -> None:
        """Write a Detail of the legacy module titled *title* (*path* in its entry, see
        :func:`legacy_detail_params`) in the loaded experiment: applied at the next load"""
        entry = self._legacy_entry_of(title)
        if entry is not None:
            entry.child(*path).setValue(value)

    def remove_legacy_entry(self, title: str) -> None:
        """Remove the legacy module titled *title* from the loaded experiment, if it is there"""
        entry = self._legacy_entry_of(title)
        if entry is not None:
            entry.remove()

    def remove_device_entry(self, title: str) -> None:
        """Remove the device titled *title* from the loaded experiment, if it is there"""
        if self._loaded is None:
            return
        entry = device_entry_of(self._loaded, title)
        if entry is not None:
            entry.remove()

    def set_device_setting(self, title: str, path: tuple[str, ...], value) -> None:
        """Write a connection setting of the device titled *title* in the loaded experiment, as unsaved changes

        Parameters
        ----------
        title : str
            The device's title.
        path : tuple of str
            The setting's path from the device's settings root.
        value
            Its new value.
        """
        if self._loaded is None:
            return
        entry = device_entry_of(self._loaded, title)
        if entry is None:
            return
        try:
            setting = entry.child('settings', *path)
        except KeyError:
            return
        setting.setValue(value)

    def set_device_info(self, title: str, name: str, value) -> None:
        """Write an ``info`` field (``init``...) of the device titled *title* in the loaded experiment, as unsaved
        changes"""
        if self._loaded is None:
            return
        entry = device_entry_of(self._loaded, title)
        if entry is not None:
            entry.child('info', name).setValue(value)

    def set_device_in_use(self, key: str, in_use: bool):
        """Write a tick of the Instruments panel in the loaded experiment, as unsaved changes

        Parameters
        ----------
        key : str
            ``'device/quantity'``, the row's key
        in_use : bool
            Whether the row is shown
        """
        from pymodaq.utils.managers.instruments.model import split_key
        if self._loaded is None:
            return
        title, name = split_key(key)
        entry = device_entry_of(self._loaded, title)
        if entry is None or name not in [child.name() for child in entry.child('quantities').children()]:
            return
        entry.child('quantities', name).setValue(in_use)

    def set_device_row_name(self, key: str, name: str):
        """Write a device row's name in the loaded experiment, as unsaved changes

        Parameters
        ----------
        key : str
            ``'device/quantity'``, the row's key
        name : str
            The name given to the row, '' for its default one
        """
        from pymodaq.utils.managers.experiment.devices import set_row_name_in_entry
        from pymodaq.utils.managers.instruments.model import split_key
        if self._loaded is None:
            return
        title, head = split_key(key)
        entry = device_entry_of(self._loaded, title)
        if entry is not None:
            set_row_name_in_entry(entry, head, name)

    def set_device_part_shown(self, key: str, label: str, shown: bool):
        """Write whether a part of a device's row is shown in the loaded experiment, as unsaved changes

        Parameters
        ----------
        key : str
            ``'device/quantity'``, the key of the quantity shown in another one's row
        label : str
            Its label
        shown : bool
            Whether it is
        """
        from pymodaq.utils.managers.experiment.devices import set_part_hidden_in_entry
        from pymodaq.utils.managers.instruments.model import split_key
        if self._loaded is None:
            return
        title, name = split_key(key)
        entry = device_entry_of(self._loaded, title)
        if entry is not None:
            set_part_hidden_in_entry(entry, name, label, hidden=not shown)

    def set_device_quantity_setting(self, key: str, name: str, value):
        """Write a setting of a device row's quantity in the loaded experiment, as unsaved changes

        Parameters
        ----------
        key : str
            ``'device/quantity'``, the row's key
        name : str
            The setting (``'wait_time'``...)
        value : object
            Its value, None for its default (then left out)
        """
        from pymodaq.utils.managers.experiment.devices import set_quantity_setting_in_entry
        from pymodaq.utils.managers.instruments.model import split_key
        if self._loaded is None:
            return
        title, head = split_key(key)
        entry = device_entry_of(self._loaded, title)
        if entry is not None:
            set_quantity_setting_in_entry(entry, head, name, value)

    def set_device_setting_quantities(self, title: str, quantities: dict[str, tuple[str, str]]):
        """Write the settings entries made quantities of the device *title* in the loaded experiment, as unsaved
        changes

        Parameters
        ----------
        title : str
            The device's title
        quantities : dict
            By name: (``'control'`` or ``'measurement'``, label)
        """
        from pymodaq.utils.managers.experiment.devices import set_setting_quantities_in_entry
        if self._loaded is None:
            return
        entry = device_entry_of(self._loaded, title)
        if entry is not None:
            set_setting_quantities_in_entry(entry, quantities)

    def get_entry_folder(self, **kwargs_to_entry_folder) -> Path:
        """Get the folder path where the managed entries are stored."""
        return get_set_experiment_path()

    def can_execute_entry(self) -> bool:
        return self.is_dashboard_available

    def _execute_entry(self, entry: Path = None, interactive: bool = True, open_instruments: bool = True,
                       asked: bool = False, **kwargs) -> bool:
        """ Execute the selected entry file to the dashboard and adds Control Modules specified in it

        Returns True if the entry has been applied otherwise False

        Should not be called directly, use :attr:`execute_entry` instead.

        Parameters
        ----------
        interactive : bool
            False for a scripted or remote loading: no question.
        open_instruments : bool
            False to load the instruments closed, whatever the experiment says.
        asked : bool
            The user was already asked about unsaved changes: one question, not two.
        """
        try:
            if (len(self.dashboard.actuators_modules) != 0 or len(self.dashboard.detector_modules) != 0 or
                    len(self.dashboard.devices) != 0):
                ret = (asked or not interactive or
                       dialog(title=f'Warning!',
                              message=f'Are you sure you want '
                                      f'to load a new {self.entry_type.capitalize()}: {entry.stem}? \n'))
                if ret:
                    # the docks are partly removed from now on: the layout must not be saved as the one of the experiment
                    self.is_loaded = False
                    self.load_attempted = True
                    self.set_loaded(None, None)  # nothing is written back while the instruments go
                    self.dashboard.remove_actuators(self.dashboard.actuators_modules)
                    self.dashboard.remove_detectors(self.dashboard.detector_modules)
                    self.dashboard.remove_devices()
                    for area in self.dashboard.dockarea.tempAreas:
                        area.window().close()
                else:
                    return False

            self.is_loaded = False
            self.load_attempted = True
            self.set_loaded(None, None)
            self._loading = self.settings
            self._open_instruments = open_instruments
            plugins_sorted, plugin_list_message = self.list_control_modules_from_experiment()
            if not open_instruments:
                for group in plugins_sorted:
                    for plugin in group:
                        plugin.do_init = False

            self.show_subentries(plugin_list_message, title=f'Loading Experiment: {self.entry}')

            self.dashboard.mainwindow.setVisible(False)
            for area in self.dashboard.dockarea.tempAreas:
                area.window().setVisible(False)

            logger.info(f"Loading {self.entry_type.capitalize()} file: {entry}")

            self.load_control_modules(plugins_sorted)

        except Exception as e:
            self._on_load_failed(e)
            return False

    def finalize_execute(self, modules: list[DAQ_Viewer | DAQ_Move] = None):
        self.close_subentries_display()
        name = self._executing_entry_name or self.entry
        if self._loading is not None:  # before the devices: their ticks are written back in it
            self.set_loaded(self._loading, name)
            self._loading = None
        self.dashboard.title = name
        self.dashboard.mainwindow.setWindowTitle(f"PyMoDAQ Dashboard: {self.dashboard.title}")



        self.dashboard.update_status(
            f"{self.entry_type.capitalize()} ({name}) has been loaded",
            log_type="log",
        )

        self.dashboard.modules_manager.add_modules(modules)  # trigger an update of the master list
        try:
            devices = devices_from_experiment(self.settings)
            open_devices, self._open_instruments = self._open_instruments, True
            self.dashboard.load_devices(devices, open_devices=open_devices)
        except ValueError as e:  # two devices with one title...: the experiment has to be fixed
            logger.error(f'The devices of {self.entry} were not loaded: {e}')
            self.dashboard.update_status(f'The devices of {self.entry} were not loaded: {e}', log_type='log')

        self.dashboard.mainwindow.setVisible(True)
        for area in self.dashboard.dockarea.tempAreas:
            area.window().setVisible(True)

        self.dashboard.update_init_tree()

        logger.info(f"{self.entry_type.capitalize()} file: {self.entry_path_from_name(name)} has been loaded")
        self.is_loaded = True
        self.set_entry_applied(True)

    def _on_load_failed(self, message: str):
        self._loading = None
        self.close_subentries_display()
        self.dashboard.mainwindow.setVisible(True)
        for area in self.dashboard.dockarea.tempAreas:
            area.window().setVisible(True)
        logger.info(message)

    def _execute_from_path(self, entry_path: Path, reload: bool, interactive: bool = True, **kwargs):
        # before the file is read: saving the loaded experiment may change it
        settled = self.settle_unsaved_loaded(f'loading {Path(entry_path).stem}', interactive=interactive)
        if settled == 'cancel':
            return
        # then the one edited in the window, this one or another: reading the file replaces its tree
        edited = self.settle_unsaved_shown(f'loading {Path(entry_path).stem}', interactive) if reload else 'none'
        if edited == 'cancel':
            return
        self._reading_file = reload
        try:
            super()._execute_from_path(entry_path, reload, interactive=interactive,
                                       asked=(settled, edited) != ('none', 'none') and interactive, **kwargs)
        finally:
            self._reading_file = False

    def execute_current_entry(self):
        """Load the selected experiment from its file, as the Experiment dock's Load does

        Not the selected tree as it is in memory, as the other managers do: the loaded experiment's unsaved changes
        are settled by one question first (see :meth:`settle_unsaved_loaded`), and a Discard must not load them.
        """
        self.execute_entry(self.entry_path_from_name(self.entry))

    def _update_entry(self, entry: Union[str, Path] = None, **kwargs):
        """ Update the Manager UI after a given entry as been selected/updated

        The loaded experiment selected shows its own tree, except for a loading, which reads the file.
        """
        if self._loaded is not None and entry.stem == self._loaded_name and not self._reading_file:
            self.settings = self._loaded
        elif entry.exists():
            self.settings = entry
            ensure_device_group(self.settings)
        else:

            self.settings = self._empty_experiment()
        self._shown_entry = entry.stem

    def setup_actions(self):
        #  nothing more than the base actions from the base class
        pass

    def connect_things(self):
        self.deleted_entry.connect(self.remove_experiment_related_files)

    def clear_related_files(self, entry: str) -> None:
        self.remove_experiment_related_files(entry)

    def related_files_copied(self, entry: str, source: str):
        return replaced_by_copies(zip(self._related_paths(source), self._related_paths(entry)))

    @staticmethod
    def _related_paths(experiment_name: str) -> list[Path]:
        """The folders and files of the other managers (and the dock layout) attached to an experiment, existing or
        not"""
        return [get_set_state_path().joinpath(experiment_name), get_set_overshoot_path().joinpath(experiment_name),
                get_set_roi_manager_path().joinpath(f'{experiment_name}.rois'),
                get_set_layout_path().joinpath(f'{experiment_name}.dock'),
                get_set_remote_path().joinpath(experiment_name)]

    @staticmethod
    def remove_experiment_related_files(experiment_name: str):
        """Remove the entries of the other managers (and the dock layout) attached to an experiment"""
        for path in ExperimentManager._related_paths(experiment_name):
            _remove(path)

    @staticmethod
    def remove_preset_related_files(preset_name: str):
        deprecation_msg('remove_preset_related_files is deprecated, use remove_experiment_related_files')
        ExperimentManager.remove_experiment_related_files(preset_name)


    @staticmethod
    def _group_plugins_by_id(plugins: list[PluginInfo]) -> list[list[PluginInfo]]:
        """Group a flat list of plugin dicts by their 'ID' key, sorted by 'status' within each group."""
        IDs = list(set(plug.id for plug in plugins))

        plugins_sorted = []
        for id in IDs:
            plug_ids: list[PluginInfo] = [plug for plug in plugins if plug.id == id]  # group plugins having the same id
            plug_ids.sort(key=lambda p: p.is_master, reverse=True)  # sort them with the fist being Master (
            plugins_sorted.append(plug_ids)
        return plugins_sorted

    def list_control_modules_from_preset(self) -> tuple[list[list[PluginInfo]], list[str]]:
        deprecation_msg('list_control_modules_from_preset is deprecated, use list_control_modules_from_experiment')
        return self.list_control_modules_from_experiment()

    def list_control_modules_from_experiment(self) -> tuple[list[list[PluginInfo]], list[str]]:
        # ################################################################

        # ##### sort plugins by IDs and within the same IDs by Master and Slave status
        plugins: list[PluginInfo] = []

        for child in (self.settings.child(ModuleType.Actuator.value).children() +
            self.settings.child(ModuleType.Detector.value).children()):

            if 'axis' in [param.name() for param in child.child('controller').children()]:
                axis_param = child.child("controller", "axis")
                axis_limits = axis_param.opts['limits']
                if isinstance(axis_limits, list):
                    axis_name = axis_param.value()
                else:
                    values = list(axis_limits.values())
                    axis_names = list(axis_limits.keys())
                    axis_name = axis_names[values.index(axis_param.value())]
            else:
                axis_name = None

            plugins.append(
                PluginInfo(
                    id = child['controller', 'controller_ID'],
                    name = child['name'],
                    class_name=child['info', 'type'],
                    type = (ModuleType.Actuator if ModuleType.Actuator.value.lower() == child.parent().name().lower()
                            else ModuleType.Detector),
                    settings=child,
                    is_master=child["controller", "controller_status"] == ControllerStatus.MASTER.value,
                    do_init=child['info', 'init'],
                    ui = child['info', 'ui'] if 'ui' in [ch.name() for ch in child.child('info').children()] else None,
                    daq_type=DAQTypesEnum[child['info', 'dim']] if 'dim' in [
                        ch.name() for ch in child.child('info').children()] else None,
                    axis_name=axis_name,
                )
            )

        plugins_sorted = self._group_plugins_by_id(plugins)

        plugin_list_message = []
        for plug_id in plugins_sorted:
            for plugin in plug_id:
                plugin_list_message.append(
                    f"Initializing {plugin.class_name} {plugin.type.value.capitalize()}:"
                    f" {plugin.name}")

        return plugins_sorted, plugin_list_message

    def load_control_modules(self, plugins_sorted: list[list[PluginInfo]]):
        """
        Load an experiment file and create the corresponding Control Modules in the Dashboard.

        Modules are created/configured/initialized one at a time by :class:`ModuleLoader`,
        which waits on each module's own signals (rather than polling) since hardware
        initialization runs asynchronously on the module's own thread.
        """
        self.actuators_modules: list[DAQ_Move] = []
        self.detector_modules: list[DAQ_Viewer] = []

        self.loader = ModuleLoader(self.dashboard.module_creator, plugins_sorted)
        self.loader.all_instruments_added.connect(self.finalize_execute)
        self.loader.load_failed.connect(self._on_load_failed)
        self.loader.module_index_init.connect(self.subentries_model.set_status)
        self.loader.start()


if __name__ == '__main__':
    from pymodaq_gui.qt_utils import mkQApp

    app = mkQApp('ExperimentManager')

    prog = ExperimentManager()
    external_ui = QtWidgets.QMainWindow()

    toolbar, menu = prog.get_external_toolbar_menu()
    external_ui.addToolBar(toolbar)
    external_ui.menuBar().addMenu(menu)

    prog.update_entry()
    prog.enable_actions(True)
    prog.mainwindow.show()
    external_ui.show()
    sys.exit(app.exec())
