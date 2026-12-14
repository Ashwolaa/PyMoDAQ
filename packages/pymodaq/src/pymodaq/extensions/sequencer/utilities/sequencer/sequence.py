from typing import Callable, Generator, Optional

import warnings
from pathlib import Path

from pymodaq_gui.utils.widgets.window import make_window
from pymodaq.extensions.sequencer.utilities.states import (
    QStateMachine, MyQFinalState, QHistoryState, QState, QAbstractTransition, TrackedTransition, InterruptState,
    ValueTransition)

from qtpy import QtWidgets, QtCore


from pymodaq.control_modules.devices.controller import Owner
from pymodaq.extensions.sequencer.utilities.element_factory import SeqEltBase, ElementError
from pymodaq.extensions.sequencer.utilities.sequencer.model_view import SequenceTreeView, SequenceTreeModel, \
    SequenceWidgetDelegate
from pymodaq.extensions.sequencer.utilities.elements.root import RootElt
from pymodaq.extensions.sequencer.utilities.elements.button import AddButtonPlaceholder
from pymodaq_utils.config import Config, GlobalConfig
from pymodaq_utils.logger import set_logger, get_module_name

from pymodaq.extensions.utils import CustomExt
from pymodaq.utils.managers.modules.runs import ChannelRun, RunRefused
from pymodaq_gui.utils.styling import ThemeColor

logger = set_logger(get_module_name(__file__))

main_config = GlobalConfig()


class Sequence(CustomExt):
    """A tree of elements run by a state machine.

    Started from its own Start button (or the Sequencer's), it claims every channel its elements, and the sequences
    it calls, move or acquire (owner ``Sequencer``): another owner holding one refuses the start, nothing runs. They
    are released when it ends or is stopped; a takeover of one of them (from the Instruments panel) stops it. A
    sequence started by a Sequence element runs under its caller's claim.
    """
    sequence_finished = QtCore.Signal()
    not_started = QtCore.Signal(str)  # (why): a start refused - an invalid element, a channel driven by another owner
    name_changed = QtCore.Signal(str, str)
    params = []

    def __init__(self, title: str, parent: QtWidgets.QWidget, dashboard):
        super().__init__(parent, dashboard, add_toolbar_break=False,
                         title=title)

        self.view: SequenceTreeView = None
        self._model: SequenceTreeModel = None

        self.log_callback: Callable = None
        self._run: Optional[ChannelRun] = None  # holds the channels while the sequence runs (see _start_run)
        self._caller: Optional['Sequence'] = None  # the sequence that started this one, through a Sequence element

        self.machine = QStateMachine()
        self.done_state = MyQFinalState()
        self.interrupt_state = InterruptState()

        self.setup_ui()
        self.setup_machine()

    @property
    def model(self) -> SequenceTreeModel:
        return self._model

    def setup_docks_and_widgets(self):
        """Mandatory method to be subclassed to setup the docks layout

        See Also
        --------
        pyqtgraph.dockarea.Dock
        """

        self.parent.setLayout(QtWidgets.QVBoxLayout())

        self.view = SequenceTreeView(parent_sequence=self,
                                     parent=self.parent,
                                     dashboard=self.dashboard)
        self._model = SequenceTreeModel(parent_sequence=self,
                                        dashboard=self.dashboard)
        self.view.setModel(self._model)

        self.delegate = SequenceWidgetDelegate()
        self.view.setItemDelegate(self.delegate)

        self.view.setSelectionMode(self.view.SelectionMode.SingleSelection)
        self.view.setDragEnabled(True)
        self.view.setDefaultDropAction(QtCore.Qt.DropAction.MoveAction)
        self.view.setAcceptDrops(True)
        self.view.setDragDropMode(self.view.DragDropMode.DragDrop)
        self.view.expandAll()
        self.view.setHeaderHidden(True)

        self.label = QtWidgets.QLabel('')
        self.statusbar.addPermanentWidget(self.label)

        self.parent.layout().addWidget(self.view)
        self.parent.layout().addWidget(self.statusbar)

    def setup_menus_and_toolbars(self, menubar: QtWidgets.QMenuBar = None):
        """Non mandatory method to be subclassed in order to create a menubar

        create menu for actions contained into the self._actions, for instance:

        See Also
        --------
        pymodaq.utils.managers.action_manager.ActionManager
        """
        self.parent.layout().insertWidget(0, self.toolbar)

    def do_things_after_ui_setup(self):
        self.create_dashboard_toolbar(add_break=False)

    def do_things_after_experiment_set(self, experiment_name: str, show_dashboard: Optional[bool] = None):
        pass

    def setup_actions(self):
        """Method where to create actions to be subclassed. Mandatory

        Examples
        --------
        >>> self.add_action('quit', 'Quit', 'close2', "Quit program")
        >>> self.add_action('grab', 'Grab', 'camera', "Grab from camera", checkable=True)
        >>> self.add_action('load', 'Load', 'Open', "Load target file (.h5, .png, .jpg) or data from camera"
            , checkable=False)
        >>> self.add_action('save', 'Save', 'SaveAs', "Save current data", checkable=False)

        See Also
        --------
        ActionManager.add_action
        """
        self.add_widget('name', QtWidgets.QLineEdit(self.title), toolbar=self.toolbar,
                        tip='Set the name of this Sequence')
        self._toolbar.addSeparator()
        self.add_action('start', 'Start', 'motion_play', "Start the Sequence",
                        icon_color=ThemeColor.GREEN, toolbar=self.toolbar)
        self.add_action('stop', 'Stop', 'stop_circle', "Stop the Sequence",
                        icon_color=ThemeColor.RED, toolbar=self.toolbar)
        self.add_action('pause', 'Pause', 'pause_circle',
                        tip="Pause/resume the sequence",
                        checkable=True, toolbar=self.toolbar,
                        icon_checked_color=ThemeColor.ORANGE)
        self._toolbar.addSeparator()

    def connect_things(self):
        """Connect actions and/or other widgets signal to methods"""
        self.connect_action('start', self.start_sequence)
        self.interrupt_state.entered.connect(self.pause_sequence)

        self.root_elt.mstate.addTransition(self.get_action('stop').triggered, self.done_state)
        self.machine.finished.connect(self.sequence_stopped)
        self.get_action('name').widget.editingFinished.connect(self.update_name)

    def update_name(self, name: str = None):
        if name is None:
            name = self.get_action('name').widget.text()
        old_name = self.title
        self.title = name
        self.name_changed.emit(old_name, name)

    @property
    def root_elt(self) -> RootElt:
        return self._model.root_elt

    def iterate_elts(self, elt: SeqEltBase = None) -> Generator[SeqEltBase, None, None]:
        if elt is None:
            elt = self.root_elt
        for elt_child in elt.children:
            yield elt_child
            if elt_child.children_allowed:
                yield from self.iterate_elts(elt_child)

    def setup_machine(self):
        for child in self.machine.children():
            if isinstance(child, QAbstractTransition):
                self.machine.removeTransition(child)
            elif isinstance(child, QState | MyQFinalState):
                self.machine.removeState(child)

        self.machine.addState(self.root_elt.mstate)
        self.machine.addState(self.done_state)
        self.machine.addState(self.interrupt_state)
        self.machine.setInitialState(self.root_elt.mstate)
        self.root_elt.mstate.addTransition(self.root_elt.mstate.finished, self.done_state)

    def recursive_disconnect_elts(self, elt: SeqEltBase=None):
        if elt is None:
            elt = self.root_elt

        for ind_child, child in enumerate(elt.children_without_add):
            # disconnecting a signal without connection raises a TypeError (PyQt) or emits a RuntimeWarning (PySide)
            for signal in (child.data_to_log_signal, child.mstate.entered):
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', RuntimeWarning)
                    try:
                        signal.disconnect()
                    except (TypeError, RuntimeError, AttributeError):
                        pass
            child.mstate.clear_state_and_transitions()
            if child.children_allowed:
                self.recursive_disconnect_elts(child)

    def selected_index_from_entered_state(self, child: SeqEltBase) -> Callable:
        return lambda: self.view.setCurrentIndex(self._model.index_from_element(child))

    def recursive_connect_elts(self, elt: SeqEltBase = None):
        if elt is None:
            elt = self.root_elt

        for ind_child, child in enumerate(elt.children_without_add):
            if self.log_callback is not None:
                child.data_to_log_signal.connect(self.log_callback)
            child.mstate.setParent(elt.mstate.children_state)
            child.mstate.entered.connect(self.selected_index_from_entered_state(child))
            child.mstate.track_transition(
                ValueTransition(self.get_action('pause').triggered,
                                True,
                                child.mstate,
                                self.interrupt_state, ))
            child.mstate.add_external_transition(self.get_action('stop').triggered, self.done_state)
            if ind_child == 0:
                elt.mstate.children_state.setInitialState(child.mstate)
            if ind_child == len(elt.children_without_add) - 1:
                child.mstate.next_state = elt.mstate.execute_state
            else:
                child.mstate.next_state = elt.children[ind_child+1].mstate
            child.mstate.add_external_transition(child.mstate.finished, child.mstate.next_state)
            child.mstate.assignProperty(self.label, 'text', repr(child))
            if child.children_allowed:
                self.recursive_connect_elts(child)

    def is_valid(self):
        res = True
        for elt in self.root_elt.get_elts(without_types=(AddButtonPlaceholder,)):
            try:
                elt.check_set_is_valid()
            except ElementError as e:
                res = False
                logger.error(str(e))
        return res

    def set_log_callback(self, log_callback: Callable):
        """ Set a Callback for all element to log (if any) their data into the log h5 file"""
        self.log_callback = log_callback

    def run_elts(self, _seen: Optional[set] = None) -> Generator[SeqEltBase, None, None]:
        """The elements a run of this sequence may execute: its own and those of the sequences it calls"""
        from pymodaq.extensions.sequencer.utilities.elements.sequence import SequenceElt
        seen = set() if _seen is None else _seen
        seen.add(self.title)
        for elt in self.root_elt.get_elts(without_types=(AddButtonPlaceholder,)):
            yield elt
            if isinstance(elt, SequenceElt) and elt.sequence_obj is not None and elt.sequence not in seen:
                yield from elt.sequence_obj.run_elts(seen)

    def used_keys(self) -> list[str]:
        """The channels moved or acquired by this sequence's elements and by the sequences it calls, each once"""
        return list(dict.fromkeys(key for elt in self.run_elts() for key in elt.used_keys()))

    def start_sequence(self, *_args):
        """Start the sequence as its own run: its channels are claimed first (see the class docstring)"""
        self._caller = None
        self._start()

    def start_as_sub_sequence(self, caller: 'Sequence'):
        """Start the sequence from *caller*'s Sequence element: a child of *caller*'s run, under its claim"""
        self._caller = caller
        self._start()

    def _start(self):
        self.set_action_enabled('start', False)
        self.recursive_disconnect_elts()
        self.label.setText('Machine starting')
        self.recursive_connect_elts()
        self.setup_machine()
        if not self.is_valid():
            self._refuse_start('Some elements are not valid, check the log')
            return
        if not self._start_run():
            return

        self.machine.start()

    def _refuse_start(self, message: str):
        self.label.setText(message)
        self.set_action_enabled('start', True)
        self.not_started.emit(message)

    def _start_run(self) -> bool:
        """Start the run holding the sequence's channels: all of them, as the Sequencer; a sub-sequence's is a child
        of its caller's run, delegated them, claiming nothing (the caller stops it on a takeover)"""
        manager = self.dashboard.modules_manager
        caller_run = self._caller.run if self._caller is not None else None
        if self._caller is not None and caller_run is None:
            self._refuse_start(f'Not started: {self._caller.title} is not running')
            return False
        run = ChannelRun(manager, Owner.SEQUENCER, parent_run=caller_run)
        keys = [key for key in self.used_keys() if key in manager.modules_name]  # unknown ones: see is_valid
        try:
            run.start(keys)  # detectors too: the sequence drives every one it uses (a sub-sequence: delegated them)
        except RunRefused as error:
            logger.error(f'The sequence {self.title} is not started: {error}')
            self._refuse_start(f'Not started: {error}')
            return False
        if caller_run is None:
            run.stopped.connect(self._on_run_stopped)
        self._run = run
        return True

    @property
    def run(self) -> Optional[ChannelRun]:
        """The run of the sequence while it runs"""
        return self._run

    def _release_channels(self):
        if self._run is None:
            return
        run, self._run = self._run, None
        try:
            run.stopped.disconnect(self._on_run_stopped)
        except (TypeError, RuntimeError):
            pass
        run.stop()

    def _on_run_stopped(self, reason: str):
        """The run stopped under the sequence (its channels taken over)"""
        self._run = None
        if self.machine.isRunning():
            self.abort(reason)

    def abort(self, message: str):
        """Stop the run because something went wrong (*message* says what): the sequence that started it too"""
        logger.error(f'Sequence {self.title} stopped: {message}')
        caller = self._caller
        self.get_action('stop').trigger()
        self.label.setText(f'Stopped: {message}')
        if caller is not None:
            caller.abort(message)

    def sequence_stopped(self):
        if self._caller is None:  # the end of a run, not of a sub sequence within one
            for elt in self.run_elts():
                elt.run_ended()
        self._release_channels()
        self._caller = None
        self.set_action_enabled('start', True)
        if not self.label.text().startswith('Stopped:'):
            self.label.setText('Machine finished')
        self.sequence_finished.emit()

    def pause_sequence(self):
        # clear previsously set transition
        for transition in self.interrupt_state.transitions():
            self.interrupt_state.removeTransition(transition)

        # add a transition to the composite state the machine was in
        # before the user pressed the pause button (restart the composite state entirely...)!
        self.interrupt_state.addTransition(ValueTransition(
            self.get_action('pause').triggered,
            False,
            self.interrupt_state,
            self.interrupt_state.source_state))

    def load_sequence(self, path: Path | dict | str):
        self._model.load_elements(path)


def main():
    import sys
    from pymodaq_gui.qt_utils import mkQApp
    from pymodaq.dashboard import create_load_dashboard
    from pymodaq.utils.shared_ui import SharedUI

    app = mkQApp('Custom Ext')

    win, dashboard = create_load_dashboard()
    win.mainwindow.setVisible(True)
    window, dockarea = make_window(area=False, title=Sequence.__name__)

    parent_widget = QtWidgets.QWidget()
    sequence = Sequence('Main', parent_widget, dashboard)
    window.setCentralWidget(parent_widget)
    shared_ui = SharedUI(window, show=True)
    shared_ui.affect_application(sequence)

    sys.exit(app.exec())


if __name__ == '__main__':
    main()
