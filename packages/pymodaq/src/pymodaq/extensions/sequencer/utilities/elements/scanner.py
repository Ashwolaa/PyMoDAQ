import functools
from typing import Any, TYPE_CHECKING

from serializall import SerializableFactory

from qtpy import QtCore, QtWidgets


from pymodaq.utils.managers.modules.runs import ChannelRun
from pymodaq.control_modules.enums import MoveType
from pymodaq.utils.managers.modules import ModuleType
from pymodaq.utils.scanner.scanner import Orientation
from pymodaq_data import DataToExport
from pymodaq_gui.parameter.pymodaq_ptypes.itemselect import ItemSelect
from pymodaq_gui.utils.widgets import SpinBox
from pymodaq.extensions.sequencer.utilities.element_factory import SeqEltBase, SeqEltFactory, ElementError, \
    SeqEltCategory
from pymodaq.extensions.sequencer.utilities.elements.repeat import RepeatElt
from pymodaq.extensions.sequencer.utilities.widget_with_toolbar import WidgetWithToolbar
from qt_themes import get_theme
from pymodaq.utils.managers.modules_manager import ModulesManager
from pymodaq.utils.scanner import Scanner

if TYPE_CHECKING:
    from pymodaq.control_modules.daq_move import DAQ_Move


ser_factory = SerializableFactory()


@SerializableFactory.register_decorator()
@SeqEltFactory.register_elt()
class ScannerElt(SeqEltBase):

    elt_name = 'scanner'
    elt_category = SeqEltCategory.ACTIONS
    children_allowed = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._ind_execute = 0
        self._scan_run: ChannelRun | None = None  # delegated the scanned actuators by the sequence's run, while scanning
        self.scanner = Scanner()
        # Scanner backing the editor popup: strongly held while the editor exists, as nothing else owns it
        self._editor_scanner: Scanner | None = None

        self._actuators_all_to_restore: list[str] = None
        self._actuators_selected_to_restore: list[str] = None
        self._scanner_dict_to_restore: dict[str, Any] | None = None  # loaded before its actuators exist

    def initialize_element(self):
        self._ind_execute = 0
        self._end_scan_run()

    def _end_scan_run(self):
        if self._scan_run is not None:
            run, self._scan_run = self._scan_run, None
            run.stop()

    def run_ended(self):
        self._end_scan_run()

    def do_things_with_dashboard(self):
        if self._actuators_all_to_restore is not None:
            act_all_to_restore: list['DAQ_Move'] = []
            for act_name in self._actuators_all_to_restore:
                if act_name in self.dashboard.modules_manager.actuators_name:
                    act_all_to_restore.append(
                        self.dashboard.modules_manager.get_mod_from_name(act_name,
                                                                         mod=ModuleType.Actuator))
            self._actuators_all_to_restore = None
        else:
            act_all_to_restore = self.dashboard.modules_manager.actuators_all

        act_selected_to_restore: list['DAQ_Move'] = []
        if self._actuators_selected_to_restore is not None:
            for act_name in self._actuators_selected_to_restore:
                if act_name in self.dashboard.modules_manager.actuators_name:
                    act_selected_to_restore.append(
                        self.dashboard.modules_manager.get_mod_from_name(act_name,
                                                                         mod=ModuleType.Actuator))
            self._actuators_selected_to_restore = None

        if self._scanner_dict_to_restore is not None:
            # changing the actuators rebuilds the scanner with its defaults: the loaded settings come back after
            loaded, self._scanner_dict_to_restore = self._scanner_dict_to_restore, None
            self.scanner.from_dict(dict(loaded, actuators=act_all_to_restore, selected=act_selected_to_restore))
        else:
            self.scanner.actuators_all = act_all_to_restore
            self.scanner.actuators = act_selected_to_restore

    def _create_widget(self, base_widget: WidgetWithToolbar) -> WidgetWithToolbar:
        self._editor_scanner = Scanner(actuators=self.scanner.actuators_all,
                                       selected_actuators=self.scanner.actuators,
                                       orientation=Orientation.HORIZONTAL)

        base_widget.insert_widget(self._editor_scanner.parent_widget)
        self._editor_scanner.settings.child('actuators').show()
        self._editor_scanner.from_dict(self.scanner.to_dict(use_real_actuators=True))

        if (base_widget.parent() is not None and
                hasattr(base_widget.parent(), 'popup_hiding')):
            base_widget.parent().popup_hiding.connect(self._on_editor_closing)

        return base_widget

    def _on_editor_closing(self):
        """ Called while the editor popup is being hidden: only schedules the copy of the editor's scanner

        The work is deferred to the event loop because the popup is hidden from within its own ``hideEvent`` and
        copying the settings back rebuilds the scanner widgets (``Scanner.set_scanner`` processes events), which
        lets Qt delete the popup while it is still in its ``hideEvent`` (the "C++ object already deleted" error).
        """
        editor_scanner = self._editor_scanner
        if editor_scanner is None:
            return
        self._editor_scanner = None
        QtCore.QTimer.singleShot(0, lambda: self._commit_editor_scanner(editor_scanner))

    def _commit_editor_scanner(self, editor_scanner: Scanner):
        """ Copy the settings of the editor's scanner back into this element's scanner"""
        self.scanner.from_dict(editor_scanner.to_dict(use_real_actuators=True))
        self.scanner.scanner.evaluate_steps()
        self.scanner.save_scanner_settings()
        if self.parent_sequence is not None:
            index_to_update = self.parent_sequence.model.index_from_element(self)
            self.parent_sequence.model.dataChanged.emit(index_to_update,
                                                        index_to_update,
                                                        [QtCore.Qt.ItemDataRole.DisplayRole])

    def _execute(self, dte: DataToExport=None):
        """One step of the scan: its actuators move, then the children execute; the sequence's state machine paces
        the steps. The scan moves through a child of the sequence's run, delegated the scanned actuators"""
        if self._ind_execute == 0:
            self.scanner.set_scan()
            self._end_scan_run()
            try:
                self._scan_run = ChannelRun(self.run.manager, parent_run=self.run).start(self.used_keys())
            except RuntimeError as error:  # not in a running sequence, or an actuator the sequence does not hold
                self.fail(f'scan not started: {error}')
                return

        if self._ind_execute < self.scanner.n_steps:
            step = self._ind_execute
            next_values = self.scanner.positions_at(step)
            try:
                self._scan_run.write(next_values, functools.partial(self._on_move_done, step=step), mode=MoveType.ABS)
            except RuntimeError as error:  # the sequence stopped meanwhile
                self._ind_execute = 0
                self.fail(f'move of step {step} refused: {error}')
                return

            """ This will execute the children state and its bundled elements n_repeat times"""
            self._ind_execute += 1
            index_to_update = self.parent_sequence.model.index_from_element(self)
            self.parent_sequence.model.dataChanged.emit(index_to_update,
                                                        index_to_update,
                                                        [QtCore.Qt.ItemDataRole.DisplayRole])
        else:
            self._ind_execute = 0
            self._end_scan_run()
            self.done_signal.emit()

    def _on_move_done(self, dte: DataToExport, failed: dict, step: int):
        """ Called once the current step is done

        Parameters
        ----------
        dte: DataToExport
            Contains the actuators dwa at the moment when the move has been set as done
            (may be slightly different from the actual target dwa due to epsilon)
        failed: dict
            The actuators that did not get there, and why: the run stops
        step: int
            Index of the scan step that has just been reached. It cannot be read from self._ind_execute that has
            already been incremented to prepare the next step (and is n_steps after the last one)
        """
        if failed:
            self._ind_execute = 0
            self._end_scan_run()
            self.fail(f'move of step {step} failed: {failed}')
            return
        self.save_data(self.scanner.positions_at(step), done=False)

        self.children_signal.emit()  # triggers the execution of this elt's first child

    def used_keys(self) -> list[str]:
        return [actuator.title for actuator in self.scanner.actuators]

    def to_dict_custom(self) -> dict[str, Any]:
        """ adds attribute to a dict in order to produce a human readable
        representation/configuration for this element

        to be reimplemented
        """
        return self.scanner.to_dict()

    def from_dict_custom(self, dict_config: dict[str, Any]):
        """ Create/set the custom part of the element to finish initialization
        using setters, attribute assignment or methods
        """
        #loading from file implies actuators is a list of str but at the moment of restoring the elt, the dashboard has
        # not been set yet and self.scanner has also no actuators yet...
        if len(dict_config['actuators']) > 0 and isinstance(dict_config['actuators'][0], str):
            self._scanner_dict_to_restore = dict(dict_config)
            self._actuators_all_to_restore = dict_config['actuators']
            dict_config['actuators'] = []  # will be restored later, when dashboard is set

        if len(dict_config['selected']) > 0 and isinstance(dict_config['selected'][0], str):
            self._actuators_selected_to_restore = dict_config['selected']
            dict_config['selected'] = []  # will be restored later, when dashboard is set

        self.scanner.from_dict(dict_config)

    def _eq(self, other: 'ScannerElt'):
        """ Custom method to reimplement to assert two elements are equals"""
        return self.scanner.to_dict() == other.scanner.to_dict()

    def __repr__(self):
        return f'{super().__repr__()} - {self.scanner} - Step:{self._ind_execute}'

    def check_set_is_valid(self):
        """ Check the validity of the element

        Will be called before executing the element. Try to make sure the element is valid or return None
        if the user may do something!
        """
        self.scanner.set_scan()
        if not (self.scanner.n_steps >= 1):
            raise ElementError(f'Element {self}: at least one scan step required')

    def size_hint(self) -> QtCore.QSize:
        return QtCore.QSize(200, 500)
