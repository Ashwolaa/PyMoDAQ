from typing import Any, TYPE_CHECKING
import weakref

from serializall import SerializableFactory

from qtpy import QtCore, QtGui

from pymodaq.control_modules.enums import ActionIconNames

from pymodaq_utils.enums import StrEnum

from pymodaq_data import DataToExport, DataWithAxes
from pymodaq_gui.parameter.pymodaq_ptypes.itemselect import ItemSelect


from pymodaq.extensions.sequencer.utilities.element_factory import SeqEltBase, SeqEltFactory, SeqEltCategory
from pymodaq.extensions.sequencer.utilities.holders.modules_manager_binding import ModulesManagerBinding
from pymodaq.extensions.sequencer.utilities.widget_with_toolbar import WidgetWithToolbar
from pymodaq.utils.managers.modules_manager import ModulesManagerParam
from pymodaq.utils.managers.modules import ModuleType
from pymodaq_gui.utils.styling import ThemeColor

if TYPE_CHECKING:
    from pymodaq.control_modules.daq_viewer import DAQ_Viewer

ser_factory = SerializableFactory()


class Status(StrEnum):
    SNAP = 'Snap'
    GRAB = 'Grab'
    STOP = 'Stop'


@SerializableFactory.register_decorator()
@SeqEltFactory.register_elt()
class GrabElt(SeqEltBase):

    elt_name = 'grab'
    elt_category = SeqEltCategory.ACTIONS
    children_allowed = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.modules_binding = ModulesManagerBinding.attach(self, on_refresh=self._on_modules_refreshed)
        self._detectors: list[str] = []
        self._selected: list[str] = []

        self._status = Status.SNAP

        self._items: weakref.ref[ItemSelect] = None
        self._stop_listening: list = []  # while a Grab started by this element runs: what stops logging its data
        # GrabElt only deals with detectors, so hide everything actuator-related in the
        # shared ModulesManager widget (it previously referenced settings children -
        # 'probe_data'/'test_actuator' - that don't exist in ModulesManager, which raised a
        # KeyError on every GrabElt construction).
        for child_name in (ModulesManagerParam.ACTUATORS, ModulesManagerParam.PROBE_ACTUATORS,
                          ModulesManagerParam.PROBE_ACTUATORS_RESULTS):
            self.modules_manager.settings.child(child_name).show(False)
        self.modules_manager.settings_tree.setVisible(False)

    @property
    def detectors(self) -> list[str]:
        return self._detectors

    @detectors.setter
    def detectors(self, value: list[str]):
        self._detectors = value

    @property
    def selected(self) -> list[str]:
        return self._selected

    @selected.setter
    def selected(self, value: list[str]):
        self._selected = value

    @property
    def status(self) -> Status | str:
        return self._status

    @status.setter
    def status(self, status: Status):
        self._status = status

    def set_status(self, status: Status):
        self.status = status

    def do_things_with_dashboard(self):
        self.modules_binding.bind()

    def _on_modules_refreshed(self):
        self.detectors = self.modules_manager.detectors_name
        self.filter_selected_wrt_manager()

    def filter_selected_wrt_manager(self):
        """  Filter selected given the presence of the detector in the manager """
        self.selected = ModulesManagerBinding.filter_selected(self.selected, self.modules_manager.detectors_name)

    def _create_widget(self, base_widget: WidgetWithToolbar) -> WidgetWithToolbar:
        item_select = ItemSelect(hasCheckbox=True, parent=base_widget)
        self._items = weakref.ref(item_select)
        item_select.set_value(dict(all_items=self.detectors,
                                   selected = self.selected,))
        item_select.itemChanged.connect(self.update_detectors_from_combo)
        base_widget.insert_widget(item_select)

        base_widget.action_group = QtGui.QActionGroup(base_widget)
        base_widget.action_group.setExclusive(True)

        base_widget.add_action(Status.SNAP, Status.SNAP,
                               icon_name=ActionIconNames.SNAP,
                               checkable=True,
                               icon_checked_color=ThemeColor.GREEN,
                               tip='Snap',
                               toolbar=base_widget.toolbar,
                               before='execute')
        base_widget.add_action(Status.GRAB, Status.GRAB,
                               icon_name=ActionIconNames.GRAB,
                               checkable=True,
                               icon_checked_color=ThemeColor.GREEN,
                               tip='Grab',
                               toolbar=base_widget.toolbar,
                               before='execute')
        base_widget.add_action(Status.STOP, Status.STOP,
                               icon_name='stop_circle',
                               tip='Stop any current Grab on the selected detectors',
                               icon_checked_color=ThemeColor.GREEN,
                               checkable=True,
                               toolbar=base_widget.toolbar,
                               before='execute')

        for action_name in Status.values():
            base_widget.action_group.addAction(base_widget.get_action(action_name))

        base_widget.action_group.triggered.connect(lambda action: self._on_actions_triggered(action.text()))
        base_widget.set_action_checked(self.status, True)
        return base_widget

    def _on_actions_triggered(self, action_name: str):
        self.status = Status(action_name)

    def update_detectors_from_combo(self):
        if self._items is not None and self._items() is not None:
            self.selected = self._items().get_value()['selected']

    def clean_signals(self):
        """Stop logging the data of the Grab this element started"""
        stops, self._stop_listening = self._stop_listening, []
        for stop in stops:
            stop()

    def run_ended(self):
        self.clean_signals()

    def get_selected_detectors(self) -> list['DAQ_Viewer']:
        return [self.modules_manager.get_mod_from_name(det, mod=ModuleType.Detector) for det in self.selected]

    def _execute(self, dte: DataToExport=None):
        self.filter_selected_wrt_manager()
        self.clean_signals()

        if len(self.selected) == 0:
            self.done_signal.emit()
        elif self.status == Status.STOP:
            try:
                failed = self.run.stop_acquisition(self.selected)
            except RuntimeError as error:  # an OwnershipError too
                failed = str(error)
            if failed:
                self.fail(f'not stopped: {failed}')
                return
            self.done_signal.emit()

        elif self.status == Status.SNAP:
            # trigger an async snap (but state holds until data has been acquired)
            try:
                self.run.read(self.selected, self._data_snapped)
            except RuntimeError as error:
                self.fail(f'not snapped: {error}')
        else:
            # trigger a grab and immediately move on to the next state! A device's is the run's: it stops at its end
            manager = self.dashboard.modules_manager
            self._stop_listening = [manager.listen(key, self._save_grabbed_dwa) for key in self.selected]
            try:
                failed = self.run.start_acquisition(self.selected,
                                                    period_ms={key: self._wait_time(key) for key in self.selected})
            except RuntimeError as error:  # an OwnershipError too
                failed = str(error)
            if failed:
                self.clean_signals()
                self.fail(f'not grabbing: {failed}')
                return
            self.done_signal.emit()

    def _wait_time(self, key: str) -> float | None:
        """The wait time set on a device quantity's row (its quantity settings), None for a legacy detector"""
        model = getattr(self.dashboard, 'instruments_model', None)
        try:
            title, name = key.split('/', 1)
            return model.quantity_setting(model.instrument(title).row_key(name), 'wait_time')
        except (ValueError, KeyError, AttributeError):
            return None

    def _save_grabbed_dwa(self, dwa: DataWithAxes):
        self._save_grabbed_data(DataToExport(dwa.origin, data=[dwa]))

    def _data_snapped(self, dte: DataToExport, missing: dict):
        if missing:
            self.fail(f'no data from {missing}')
            return
        dte.name = dte[0].origin
        self.save_data(dte)  # emits the done_signal

    def used_keys(self) -> list[str]:
        return list(self.selected)

    def _save_grabbed_data(self, dte: DataToExport):
        """ Log data of a running grab without emitting the done_signal

        The element is already done (it moved on just after starting the grab). Calls save_data (without
        underscore) to trigger whatever is necessary in base class. You can do specific things in the
        _save_data reimplemented method
        """
        self.save_data(dte, done=False)

    def _save_data(self, dte: DataToExport):
        #todo: do whatever is needed with those data,
        # a log mechanism is already implemented within save_data (and the main Sequencer app)
        pass

    def to_dict_custom(self) -> dict[str, Any]:
        """ adds attribute to a dict in order to produce a human readable
        representation/configuration for this element

        to be reimplemented
        """
        return {'detectors': self.detectors,
                'selected': self.selected,
                'status': self.status.value,}

    def from_dict_custom(self, dict_config: dict[str, Any]):
        """ Create/set the custom part of the element to finish initialization
        using setters, attribute assignment or methods
        """
        self.detectors = dict_config.pop('detectors', [])
        self.selected = dict_config.pop('selected', [])
        self.status = Status(dict_config.pop('status', Status.SNAP.value))

    def _eq(self, other: 'GrabElt'):
        """ Custom method to reimplement to assert two elements are equals"""
        return (self.detectors == other.detectors and
                self.selected == other.selected and
                self.status == other.status)

    def __repr__(self):
        return f"{super().__repr__()} - {self.selected} - {self.status}"

    def size_hint(self) -> QtCore.QSize:
        return QtCore.QSize(250, 250)

    def check_set_is_valid(self):
        """ Check the validity of the element

        Will be called before executing the element. Try to make sure the element is valid or return None
        if the user may do something!
        """
        return None
