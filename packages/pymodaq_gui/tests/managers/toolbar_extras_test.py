"""ToolbarExtras: the optional actions of a toolbar, pinned on it or in its ⋯ menu; the columns of stacked toolbars"""
from qtpy import QtWidgets

from pymodaq_gui.managers.action_manager import ActionManager
from pymodaq_gui.managers.toolbar_extras import ToolbarExtras
from pymodaq_gui.utils.widgets.label import ElidedLabel, ElidedLabelWithFont
from pymodaq_gui.utils.widgets.toolbar_columns import (BlankCell, line_up, set_column_width, shrink_column,
                                                           spare_width)


def make_extras(qtbot):
    """A toolbar with the extras a (pinned), b (in the menu) and the group c (in the menu, shown while checked)"""
    toolbar = QtWidgets.QToolBar()
    qtbot.addWidget(toolbar)
    manager = ActionManager(toolbar=toolbar)
    extras = ToolbarExtras(toolbar)
    for name in ('a', 'b'):
        manager.add_action(name, name.upper(), 'home', checkable=True, auto_toolbar=False)
        extras.add_action(name, manager.get_action(name), pinned=name == 'a')
    button = manager.add_action_group('c', 'C', 'home', checkable=True,
                                      secondary_actions=[dict(short_name='c_more', name='More')])
    extras.add_group('c', button, pinned=False, show_when_checked=True)
    return manager, extras


def on_toolbar(extras) -> list:
    """The extras having a visible button on the toolbar, in order"""
    keys = {extra.place: key for key, extra in extras._extras.items()}
    return [keys[place] for place in extras.toolbar.actions() if place in keys and place.isVisible()]


def test_pins_choose_what_the_toolbar_shows(qtbot):
    manager, extras = make_extras(qtbot)
    changes = []
    extras.pin_changed.connect(lambda key, pinned: changes.append((key, pinned)))
    assert on_toolbar(extras) == ['a']
    extras.set_pinned('b', True)
    extras.set_pinned('a', False)
    assert on_toolbar(extras) == ['b'] and changes == [('b', True), ('a', False)]
    extras.restore_pins({'c': True})  # the others: their default
    assert on_toolbar(extras) == ['a', 'c'] and len(changes) == 2


def test_the_menu_has_a_pin_for_each_extra(qtbot):
    manager, extras = make_extras(qtbot)
    extras.menu.aboutToShow.emit()
    pins = {pin.objectName(): pin for action in extras.menu.actions() if hasattr(action, 'defaultWidget')
            for pin in action.defaultWidget().findChildren(QtWidgets.QToolButton) if pin.objectName()}
    assert {name: pin.isChecked() for name, pin in pins.items()} == {'pin_a': True, 'pin_b': False, 'pin_c': False}
    assert manager.get_action('c_more') in extras.menu.actions()  # the entries of a group not on the toolbar
    pins['pin_b'].click()
    assert on_toolbar(extras) == ['a', 'b']


def test_an_extra_that_matters_is_shown_while_checked(qtbot):
    manager, extras = make_extras(qtbot)
    manager.get_action('c').setChecked(True)
    assert on_toolbar(extras) == ['a', 'c']
    extras.fold(10000)  # no room at all: it stays
    assert on_toolbar(extras) == ['c']
    manager.get_action('c').setChecked(False)
    assert on_toolbar(extras) == []


def test_a_hidden_action_is_nowhere(qtbot):
    manager, extras = make_extras(qtbot)
    manager.set_action_visible('a', False)
    extras.menu.aboutToShow.emit()
    assert on_toolbar(extras) == [] and len([action for action in extras.menu.actions()
                                             if hasattr(action, 'defaultWidget')]) == 2
    for name in ('b', 'c'):
        manager.set_action_visible(name, False)
    assert not extras._more_place.isVisible()  # nothing in the menu


def test_the_last_extras_are_folded_first(qtbot):
    manager, extras = make_extras(qtbot)
    extras.set_pinned('b', True)
    extras.fold(1)
    assert on_toolbar(extras) == ['a'] and extras.wants_room('b') and extras.is_pinned('b')
    extras.fold(0)
    assert on_toolbar(extras) == ['a', 'b']


def test_an_extra_with_a_cell_stays_there(qtbot):
    """Among the fixed part, next to what it belongs with; it is folded only when asked for"""
    _, extras = make_extras(qtbot)
    cell = QtWidgets.QWidget()
    QtWidgets.QHBoxLayout(cell).setContentsMargins(0, 0, 0, 0)
    extras.toolbar.insertWidget(extras.toolbar.actions()[0], cell)
    spinbox = QtWidgets.QSpinBox()
    extras.add_widget('value', spinbox, 'A value', cell=cell)
    assert extras.keys()[0] == 'value' and 'value' not in extras.output_keys()
    assert cell.isAncestorOf(spinbox) and cell.sizeHint().width() > 0
    extras.fold(10000)
    assert extras.is_shown('value') and on_toolbar(extras) == []
    extras.fold(0, also=['value'])
    assert not extras.is_shown('value') and cell.sizeHint().width() == 0 and on_toolbar(extras) == ['a']
    extras.fold(0)
    assert extras.is_shown('value')
    assert extras.remove('value') is spinbox and spinbox.parent() is None
    assert cell.sizeHint().width() == 0


def test_a_widget_is_lent_to_the_menu_while_it_is_not_on_the_toolbar(qtbot):
    manager, extras = make_extras(qtbot)
    spinbox = QtWidgets.QSpinBox()
    extras.add_widget('value', spinbox, 'A value', pinned=False)
    assert on_toolbar(extras) == ['a']
    extras.menu.aboutToShow.emit()
    assert not extras.toolbar.isAncestorOf(spinbox) or extras.menu.isAncestorOf(spinbox)
    extras.menu.aboutToHide.emit()
    assert not extras.menu.isAncestorOf(spinbox) and extras.toolbar.isAncestorOf(spinbox)
    extras.menu.aboutToShow.emit()
    extras.menu.aboutToShow.emit()  # filled again: the menu deletes its rows, not what it was lent
    extras.set_pinned('value', True)  # as with its pin, the menu still open
    assert on_toolbar(extras) == ['a', 'value'] and not extras.menu.isAncestorOf(spinbox)
    spinbox.setValue(3)
    assert spinbox.value() == 3


def test_a_removed_extra_can_come_back_with_its_pin(qtbot):
    manager, extras = make_extras(qtbot)
    changes = []
    extras.layout_changed.connect(lambda: changes.append(True))
    spinbox = QtWidgets.QSpinBox()
    qtbot.addWidget(spinbox)
    extras.add_widget('value', spinbox, 'A value', pinned=False)
    extras.set_pinned('value', True)
    extras.menu.aboutToShow.emit()
    changes.clear()
    assert extras.remove('value') is spinbox and spinbox.parent() is None
    assert 'value' not in extras.keys() and changes == [True]
    extras.add_widget('value', spinbox, 'A value', pinned=False)
    assert on_toolbar(extras) == ['a', 'value']
    assert extras.remove('a') is None and on_toolbar(extras) == ['value']


def test_modes_can_have_other_names_than_their_actions(qtbot):
    toolbar = QtWidgets.QToolBar()
    qtbot.addWidget(toolbar)
    manager = ActionManager(toolbar=toolbar)
    manager.add_action('power_read', 'Read', auto_toolbar=False)
    button = manager.add_action_modes({'snap': 'power_read'})
    assert button.mode == 'snap' and button.defaultAction() is manager.get_action('power_read')
    assert button.menu() is None  # a single mode: nothing to choose


def test_columns_are_as_wide_as_their_widest_widget(qtbot):
    texts = [QtWidgets.QLabel('x'), QtWidgets.QLabel('a longer text')]
    blanks = [BlankCell(), BlankCell(), BlankCell()]
    for widget in (*texts, *blanks):
        qtbot.addWidget(widget)
    line_up([{'name': texts[0], 'unused': blanks[0]}, {'name': texts[1], 'unused': blanks[1]},
             {'name': blanks[2], 'other': None}])
    assert texts[0].width() == blanks[2].width() == texts[1].sizeHint().width()
    assert blanks[0].maximumWidth() == 0


def test_a_column_shrinks_down_to_its_minimum(qtbot):
    label, blank = QtWidgets.QLabel('-'), BlankCell()
    for widget in (label, blank):
        qtbot.addWidget(widget)
    set_column_width(label, 150, 80)  # whatever it shows
    line_up([{'value': label}, {'value': blank}])
    assert label.minimumWidth() == blank.minimumWidth() == 150 and spare_width([label, blank]) == 70
    assert shrink_column([label, blank], 0) == 0 and label.minimumWidth() == 150
    assert shrink_column([label, blank], 50) == 0 and label.maximumWidth() == blank.maximumWidth() == 100
    assert shrink_column([label, blank], 50) == 30 and label.minimumWidth() == 80
    assert spare_width([BlankCell()]) == 0


def test_an_elided_label_paints_a_shortened_text(qtbot):
    """Its own ``paintEvent``, also for the subclass with a font (PySide6 is picky with multiple inheritance)"""
    for cls in (ElidedLabel, ElidedLabelWithFont):
        label = cls('a rather long name')
        qtbot.addWidget(label)
        full = label.sizeHint().width()
        assert label.width_for(4) < full and label.width_for(1000) == full
        label.setFixedWidth(label.width_for(8))
        assert label.is_elided() and label.text() == 'a rather long name'
        image = label.grab().toImage()
        assert len({image.pixel(x, y) for x in range(image.width()) for y in range(image.height())}) > 1


def test_an_elided_label_forgets_the_width_of_its_column(qtbot):
    """Once lined up with a longer name, then styled again, a QLabel would ask for the width it had there"""
    name, longer = ElidedLabel('short'), ElidedLabel('something much longer')
    for label in (name, longer):
        qtbot.addWidget(label)
    alone = name.sizeHint().width()
    line_up([{'name': name}, {'name': longer}])
    assert name.width() == longer.sizeHint().width() > alone
    name.setStyleSheet('color: red;')
    line_up([{'name': name}])
    assert name.width() == name.sizeHint().width() == alone


def test_a_label_keeps_room_for_its_states(qtbot):
    label = ElidedLabel('Motion')
    qtbot.addWidget(label)
    alone = label.sizeHint().width()
    label.set_state('idle', ['idle', 'moving a lot'])
    width = label.sizeHint().width()
    label.set_state('moving a lot')
    assert label.sizeHint().width() == width > alone and label.text() == 'Motion'
    label.set_state(None)
    assert label.sizeHint().width() == alone
