"""The Instruments panel drives an instrument through the Instrument interface only: a fake with no controller and no
legacy module behind it is shown, edited, opened and removed as a device or a legacy controller is"""
from __future__ import annotations

import pytest
from pymodaq_gui.utils.status_palette import Status

from pymodaq.utils.managers.instruments.model import Detail, Instrument, InstrumentsModel, Item, Role
from pymodaq.utils.managers.instruments.panel import InstrumentsPanel


class FakeInstrument(Instrument):
    """The Instrument interface, nothing behind it: what it is asked is recorded"""

    def __init__(self, title='fake', rows=(), removable=True, accepts_slaves=False, removed_along=(),
                 has_own_dock=False):
        super().__init__(title)
        self.removable = removable
        self.accepts_slaves = accepts_slaves
        self._along = list(removed_along)
        self.has_own_dock = has_own_dock
        self.asked: list = []
        self._opened = False
        self._claims: dict[str, dict[str, str]] = {}
        self._details = [Detail(path=('gain',), name='gain', title='Gain:', type='int', value=1),
                         Detail(path=('port',), name='port', title='Port:', type='str', value='COM1',
                                readonly_while_open=True)]
        self.row_heads = list(rows)
        self._channels = {head: [head] for head in rows}
        self._row_of = {head: head for head in rows}
        self.items = [Item(key=f'{title}/{head}', name=head, label=head, role=Role.CONTROL, instrument=self,
                           tickable=True) for head in rows]

    @property
    def removed_along(self) -> list[str]:
        return list(self._along)

    @property
    def initialized(self) -> bool:
        return self._opened

    def initialize(self, do_init: bool = True) -> None:
        self.asked.append(('initialize', do_init))
        self._opened = do_init
        self._set_status(Status.IDLE if do_init else Status.OFF)
        self.details_changed.emit()  # read-only while open

    def show_settings(self, show: bool = True) -> None:
        self.asked.append(('show_settings', show))

    def details(self) -> list[Detail]:
        return list(self._details)

    def set_detail(self, path: tuple, value) -> None:
        self.asked.append(('set_detail', path, value))
        for detail in self._details:
            if detail.path == path:
                detail.value = value

    def change_detail_elsewhere(self, path: tuple, value) -> None:
        for detail in self._details:
            if detail.path == path:
                detail.value = value
        self.details_changed.emit()

    def claimed(self, head: str) -> dict[str, str]:
        return dict(self._claims.get(head, {}))

    def claim(self, head: str, owner: str) -> None:
        self._claims[head] = {head: owner}
        self._set_item(self.item(f'{self.title}/{head}'), owner=owner)

    def take_over(self, name: str) -> None:
        self.asked.append(('take_over', name))


@pytest.fixture
def shown(qtbot):
    """A panel showing one FakeInstrument, with a row"""
    model = InstrumentsModel()
    fake = model.add(FakeInstrument(rows=['x'], accepts_slaves=True, removed_along=['slave']), in_use={'x'})
    panel = InstrumentsPanel(model)
    qtbot.addWidget(panel.widget)
    yield panel, model, fake
    panel.stop_following()


def details_of(panel, instrument):
    return panel.instrument_param(instrument).child('details')


def texts(menu):
    return [action.text() for action in menu.actions() if not action.isSeparator()]


class TestDetails:

    def test_its_details_are_shown_as_it_states_them(self, shown):
        panel, _model, fake = shown
        details = details_of(panel, fake)
        assert [child.title() for child in details.children()] == ['Gain:', 'Port:']
        assert details['gain'] == 1 and details['port'] == 'COM1' and not details.child('port').opts['readonly']

    def test_an_edit_goes_to_the_instrument(self, shown):
        panel, _model, fake = shown
        details_of(panel, fake).child('gain').setValue(3)
        assert ('set_detail', ('gain',), 3) in fake.asked

    def test_a_detail_changed_elsewhere_is_shown(self, shown):
        panel, _model, fake = shown
        fake.change_detail_elsewhere(('port',), 'COM2')
        assert details_of(panel, fake)['port'] == 'COM2'
        assert ('set_detail', ('port',), 'COM2') not in fake.asked  # shown, not sent back

    def test_a_detail_applied_at_opening_is_read_only_while_open(self, shown):
        panel, _model, fake = shown
        fake.initialize(True)
        assert details_of(panel, fake).child('port').opts['readonly']
        assert not details_of(panel, fake).child('gain').opts['readonly']
        fake.initialize(False)
        assert not details_of(panel, fake).child('port').opts['readonly']


class TestTitleLineAndMenu:

    def test_open_and_settings_are_asked_to_the_instrument(self, shown):
        panel, _model, fake = shown
        group = panel.instrument_param(fake)
        group.sig_ini_requested.emit(group, True)
        group.sig_settings_requested.emit(group, True)
        assert ('initialize', True) in fake.asked and ('show_settings', True) in fake.asked

    def test_the_menu_follows_what_it_states(self, shown):
        panel, _model, fake = shown
        assert texts(panel.menu_for(panel.instrument_param(fake))) == ['Add…', 'Add Slave of fake…', 'Open', 'Remove']

    def test_an_instrument_that_is_not_removable_offers_no_remove(self, qtbot):
        model = InstrumentsModel()
        fake = model.add(FakeInstrument(removable=False))
        panel = InstrumentsPanel(model)
        qtbot.addWidget(panel.widget)
        try:
            assert 'Remove' not in texts(panel.menu_for(panel.instrument_param(fake)))
            assert not panel.instrument_param(fake).opts['removable']
        finally:
            panel.stop_following()

    def test_no_own_dock_unless_it_has_one(self, shown):
        panel, _model, fake = shown
        assert not panel.instrument_param(fake).opts['own_dock']


class TestRemove:

    def test_it_is_removed_once_confirmed_naming_what_goes_with_it(self, shown):
        panel, model, fake = shown
        asked, requested = [], []
        model.remove_requested.connect(requested.append)
        panel.confirm_remove = lambda title, along: asked.append((title, along)) or False
        panel.instrument_param(fake).request_remove()
        assert asked == [('fake', ['slave'])] and requested == []
        panel.confirm_remove = lambda title, along: True
        panel.instrument_param(fake).request_remove()
        assert requested == [fake]

    def test_it_is_not_removed_while_something_launches_one_of_its_rows(self, shown):
        panel, model, fake = shown
        requested, told = [], []
        model.remove_requested.connect(requested.append)
        panel.confirm_remove = lambda title, along: pytest.fail('nothing to confirm')
        panel.tell = told.append
        fake.claim('x', 'Scan')
        panel.instrument_param(fake).request_remove()
        assert requested == [] and told == ['fake is not removed: Scan launches x. Stop it, or take x over, first.']


class TestRows:

    def test_its_rows_are_ticked_through_the_model(self, shown):
        panel, model, _fake = shown
        assert panel.item_param('fake/x').value()
        panel.item_param('fake/x').setValue(False)
        assert not model.is_in_use('fake/x')

    def test_a_launched_row_is_taken_over_through_the_instrument(self, shown):
        panel, _model, fake = shown
        fake.claim('x', 'Scan')
        assert panel.item_param('fake/x').opts['context'] == {'take_over:x': 'Take over x from Scan'}
        panel.confirm_take_over = lambda label, role, owner: True
        panel.menu_changed(panel.item_param('fake/x'), 'take_over:x')
        assert ('take_over', 'x') in fake.asked
