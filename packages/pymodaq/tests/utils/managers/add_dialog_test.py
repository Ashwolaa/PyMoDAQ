"""The Add dialog of the Experiment dock: one searchable list, the fields of what is chosen, nothing opened by default"""
import pytest
import qt_themes
from pymodaq_utils.config import GlobalConfig

from pymodaq.utils.managers.instruments.add_dialog import AddCatalog, AddChoice, AddDialog, Kind

config = GlobalConfig()

SERIAL_PARAMS = [{'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
                 {'title': 'Gain:', 'name': 'gain', 'type': 'int', 'value': 1}]


@pytest.fixture
def catalog():
    return AddCatalog(devices=['thermometer', 'serial'],
                      actuators={'Mock': ['X', 'Y'], 'Plain': []},
                      detectors={'DAQ0D': ['Mock'], 'DAQ2D': ['Mock', 'Camera']},
                      masters={'stage': Kind.ACTUATOR, 'camera': Kind.DETECTOR})


@pytest.fixture
def dialog(qtbot, catalog):
    qt_themes.set_theme(theme=config('gui', 'style', 'theme')[0], style=config('gui', 'style', 'style')[0])
    taken = {'stage', 'camera', 'thermometer'}
    dialog = AddDialog(catalog,
                       connection_params=lambda device: SERIAL_PARAMS if device == 'serial' else [],
                       name_problem=lambda name: f'{name!r} is taken' if name in taken else None)
    qtbot.addWidget(dialog)
    return dialog


def listed(dialog) -> dict[str, list[str]]:
    """The plugins shown, by group heading"""
    return {group: plugins for group, plugins in dialog.shown().items() if plugins}


def test_everything_is_listed_by_kind(dialog):
    assert listed(dialog) == {'Devices': ['thermometer', 'serial'], 'Actuators': ['Mock', 'Plain'],
                              'Detectors 0D': ['Mock'], 'Detectors 2D': ['Mock', 'Camera']}


def test_the_search_keeps_the_matches_of_every_kind(dialog):
    dialog.search.setText('moc')
    assert listed(dialog) == {'Actuators': ['Mock'], 'Detectors 0D': ['Mock'], 'Detectors 2D': ['Mock']}
    dialog.search.setText('CAM')
    assert listed(dialog) == {'Detectors 2D': ['Camera']}


def test_nothing_chosen_nothing_to_accept(dialog):
    assert not dialog.ok_button.isEnabled()
    dialog.select(Kind.DEVICE, 'serial')
    assert dialog.ok_button.isEnabled()


def test_a_device_shows_its_connection_settings_only(dialog):
    dialog.select(Kind.DEVICE, 'serial')
    assert dialog.connection_tree.isVisibleTo(dialog)
    assert not dialog.axis.isVisibleTo(dialog) and not dialog.role.isVisibleTo(dialog)
    assert [child.name() for child in dialog.connection.children()] == ['port']  # not the gain: a tuning
    assert dialog.open_box.text() == 'Open after adding'


def test_a_device_without_connection_settings_hides_the_box(dialog):
    dialog.select(Kind.DEVICE, 'thermometer')
    assert not dialog.connection_tree.isVisibleTo(dialog)


def test_an_actuator_shows_its_axes_and_master_or_slave(dialog):
    dialog.select(Kind.ACTUATOR, 'Mock')
    assert dialog.axis.isVisibleTo(dialog) and dialog.role.isVisibleTo(dialog)
    assert not dialog.connection_tree.isVisibleTo(dialog)
    assert [dialog.axis.itemText(i) for i in range(dialog.axis.count())] == ['X', 'Y']
    assert [dialog.role.itemText(i) for i in range(dialog.role.count())] == ['Master', 'Slave of stage',
                                                                             'Slave of camera']
    assert dialog.open_box.text() == 'Initialise after adding'
    dialog.select(Kind.ACTUATOR, 'Plain')
    assert not dialog.axis.isVisibleTo(dialog)  # no axes to choose


def test_a_detector_shows_master_or_slave_but_no_axis(dialog):
    dialog.select(Kind.DETECTOR, 'Camera', daq_type='DAQ2D')
    assert dialog.role.isVisibleTo(dialog) and not dialog.axis.isVisibleTo(dialog)


def test_the_title_is_suggested_after_the_plugin_and_numbered_if_taken(dialog):
    dialog.select(Kind.DEVICE, 'serial')
    assert dialog.title.text() == 'serial'
    dialog.select(Kind.DEVICE, 'thermometer')
    assert dialog.title.text() == 'thermometer_2'


def test_a_title_typed_is_kept_when_another_plugin_is_chosen(dialog):
    dialog.select(Kind.DEVICE, 'serial')
    dialog.title.setText('my port')
    dialog.select(Kind.DEVICE, 'thermometer')
    assert dialog.title.text() == 'my port'


def test_nothing_is_opened_by_default(dialog):
    for kind, plugin, daq_type in ((Kind.DEVICE, 'serial', None), (Kind.ACTUATOR, 'Mock', None),
                                   (Kind.DETECTOR, 'Mock', 'DAQ0D')):
        dialog.select(kind, plugin, daq_type=daq_type)
        assert not dialog.open_box.isChecked()


def test_a_device_choice_holds_its_connection_settings(dialog):
    dialog.select(Kind.DEVICE, 'serial')
    dialog.connection.child('port').setValue('COM7')
    dialog.open_box.setChecked(True)
    choice = dialog.choice()
    assert (choice.kind, choice.plugin, choice.title, choice.open) == (Kind.DEVICE, 'serial', 'serial', True)
    assert choice.connection_state['children']['port']['value'] == 'COM7'


def test_a_slave_choice_names_its_master(dialog):
    dialog.select(Kind.ACTUATOR, 'Mock')
    dialog.axis.setCurrentText('Y')
    dialog.role.setCurrentIndex(1)
    assert dialog.choice() == AddChoice(kind=Kind.ACTUATOR, plugin='Mock', title='Mock', axis='Y',
                                        slave_of='stage', open=False)


def test_a_detector_choice_holds_its_dimension(dialog):
    dialog.select(Kind.DETECTOR, 'Mock', daq_type='DAQ2D')
    choice = dialog.choice()
    assert (choice.kind, choice.daq_type, choice.slave_of) == (Kind.DETECTOR, 'DAQ2D', None)


def test_a_refused_title_is_said_in_the_dialog_and_not_accepted(dialog):
    dialog.select(Kind.DEVICE, 'serial')
    dialog.title.setText('stage')
    dialog.ok_button.click()
    assert dialog.result() != dialog.DialogCode.Accepted
    assert "'stage' is taken" in dialog.problem.text() and dialog.problem.isVisibleTo(dialog)
    dialog.title.setText('')
    dialog.ok_button.click()
    assert 'A name is needed' in dialog.problem.text()
    dialog.title.setText('free')
    dialog.ok_button.click()
    assert dialog.result() == dialog.DialogCode.Accepted


def test_slave_of_keeps_the_master_s_kind_and_is_set(qtbot, catalog):
    dialog = AddDialog(catalog, slave_of='camera')
    qtbot.addWidget(dialog)
    assert list(listed(dialog)) == ['Detectors 0D', 'Detectors 2D']
    dialog.select(Kind.DETECTOR, 'Mock', daq_type='DAQ0D')
    assert dialog.role.currentText() == 'Slave of camera'
    assert dialog.choice().slave_of == 'camera'


def test_a_single_match_is_chosen(qtbot):
    dialog = AddDialog(AddCatalog(devices=['serial']))
    qtbot.addWidget(dialog)
    assert dialog.ok_button.isEnabled() and dialog.choice().plugin == 'serial'
