"""The flexible end of a toolbar: optional actions, pinned on the toolbar or kept in its ``⋯`` menu

The fixed part of a toolbar keeps the same buttons at the same place; what is optional goes in its
:class:`ToolbarExtras`, where the user chooses, with the pin next to each entry of the menu, what the toolbar shows.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from qtpy import QtCore, QtGui, QtWidgets

from pymodaq_gui.managers.action_group import ActionGroupButton
from pymodaq_gui.utils.widgets.push import ToolButtonIcon

__all__ = ['ToolbarExtras', 'pin_icon']

PIN_SIZE = 16


def pin_icon(pinned: bool, color: Optional[QtGui.QColor] = None) -> QtGui.QIcon:
    """A pushpin: filled when *pinned*, its outline otherwise. In the text colour of the theme by default"""
    if color is None:
        color = QtWidgets.QApplication.palette().color(QtGui.QPalette.ColorRole.WindowText)
    scale = 4  # drawn large, scaled down by the icon
    pixmap = QtGui.QPixmap(PIN_SIZE * scale, PIN_SIZE * scale)
    pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.scale(scale, scale)
    pen = QtGui.QPen(color, 1.3)
    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawLine(QtCore.QPointF(8, 10), QtCore.QPointF(8, 15))  # the needle
    if pinned:
        painter.setBrush(color)
    points = ((5, 1.5), (11, 1.5), (10, 3), (10, 7), (12.5, 10), (3.5, 10), (6, 7), (6, 3))
    painter.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in points]))
    painter.end()
    return QtGui.QIcon(pixmap)


@dataclass
class _Extra:
    button: QtWidgets.QWidget  # what the toolbar shows: the button of the action, or the room of the widget
    place: QtGui.QAction  # the action of the toolbar holding the button: shows and hides it
    action: QtGui.QAction
    pinned: bool  # unless the user chose otherwise
    show_when_checked: bool
    widget: Optional[QtWidgets.QWidget] = None  # of an extra that is not a button, see add_widget


class ToolbarExtras(QtCore.QObject):
    """The optional actions of a toolbar, after its fixed ones: pinned ones have a button, all are in the ``⋯`` menu

    An action keeps its own state: hidden (``setVisible(False)``), it is neither on the toolbar nor in the menu, and it
    is disabled in both at once.

    Parameters
    ----------
    toolbar: QToolBar
        The toolbar, its fixed part already there: the extras are added at its end.

    Signals
    -------
    pin_changed: (key: str, pinned: bool)
        the user pinned or unpinned an extra
    pins_reset:
        the pins the user chose for this toolbar are forgotten
    layout_changed:
        the toolbar shows other extras than before: its width changed
    """
    pin_changed = QtCore.Signal(str, bool)
    pins_reset = QtCore.Signal()
    layout_changed = QtCore.Signal()

    def __init__(self, toolbar: QtWidgets.QToolBar) -> None:
        super().__init__(toolbar)
        self.toolbar = toolbar
        self._extras: dict[str, _Extra] = {}
        self._chosen: dict[str, bool] = {}  # the user's pins for this toolbar, over the default ones
        self._defaults: dict[str, bool] = {}  # the user's pins for all toolbars of this kind, over the author's
        self.customize: Optional[Callable[[], None]] = None  # opens the window setting the layout, if there is one
        self._folded: set[str] = set()  # pinned, but in the menu only for want of room: see fold
        self.more_button = ToolButtonIcon(parent=toolbar)
        self.more_button.setText('⋯')
        self.more_button.setToolTip('More actions, and what to pin on the toolbar')
        self.more_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_button.setStyleSheet('QToolButton::menu-indicator { image: none; }')
        self.menu = QtWidgets.QMenu(self.more_button)
        self.menu.aboutToShow.connect(self._fill_menu)
        self.menu.aboutToHide.connect(self._take_widgets_back)
        self.more_button.setMenu(self.menu)
        self._more_place = toolbar.addWidget(self.more_button)
        self._more_place.setVisible(False)

    # ── What there is ────────────────────────────────────────────────────────

    def add_action(self, key: str, action: QtGui.QAction, pinned: bool = True,
                   show_when_checked: bool = False) -> None:
        """Add *action*, which must not be on the toolbar already

        Parameters
        ----------
        key: str
            identifies the extra, e.g. in the saved pins
        action: QAction
        pinned: bool
            on the toolbar unless the user unpins it, otherwise in the menu unless the user pins it
        show_when_checked: bool
            on the toolbar while it is checked, pinned or not: for what changes the data and must not be forgotten
        """
        if action.parent() is None:  # an unparented action would keep the UI alive
            action.setParent(self.toolbar)
        button = ToolButtonIcon(parent=self.toolbar, follow_toolbar_style=True)
        button.setDefaultAction(action)
        self._add(key, _Extra(button, self.toolbar.insertWidget(self._more_place, button), action, pinned,
                              show_when_checked))

    def add_group(self, key: str, button: ActionGroupButton, pinned: bool = True,
                  show_when_checked: bool = False) -> None:
        """Add a group of actions (see ``ActionManager.add_action_group``) having a primary action, already on the
        toolbar. Not pinned, its entries are in the menu, below it. See :meth:`add_action`"""
        place = next(place for place in self.toolbar.actions() if self.toolbar.widgetForAction(place) is button)
        self.toolbar.insertAction(self._more_place, place)  # moved there if it was elsewhere
        self._add(key, _Extra(button, place, button.defaultAction(), pinned, show_when_checked))

    def add_widget(self, key: str, widget: QtWidgets.QWidget, text: str, pinned: bool = True) -> None:
        """Add *widget*, for what a button is not enough for, e.g. a value and the buttons setting it. Not on the
        toolbar, it is in the menu, after *text*, and works there. See :meth:`add_action`"""
        room = QtWidgets.QWidget(self.toolbar)
        layout = QtWidgets.QHBoxLayout(room)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget)
        widget.show()
        self._add(key, _Extra(room, self.toolbar.insertWidget(self._more_place, room), QtGui.QAction(text, room),
                              pinned, False, widget))

    def remove(self, key: str) -> Optional[QtWidgets.QWidget]:
        """Forget an extra, but not whether the user pinned it, should it come back

        Returns
        -------
        QWidget, optional
            the widget of one added with :meth:`add_widget`, without a parent: it is the caller's again
        """
        self._take_widgets_back()  # clearing the menu, which may show it, deletes what is in it
        self.menu.clear()
        extra = self._extras.pop(key)
        self._folded.discard(key)
        if extra.widget is not None:
            extra.widget.setParent(None)
        self.toolbar.removeAction(extra.place)
        extra.place.deleteLater()  # and the button with it
        self._update_toolbar()
        self.layout_changed.emit()
        return extra.widget

    def _add(self, key: str, extra: _Extra) -> None:
        if key in self._extras:
            raise KeyError(f'There is already an extra {key}')
        self._extras[key] = extra
        extra.action.changed.connect(self._refresh)  # checked, or visible
        extra.action.visibleChanged.connect(self._refresh)  # after the button of a group, which follows it as well
        self._refresh()

    def keys(self) -> list[str]:
        return list(self._extras)

    # ── Pins ─────────────────────────────────────────────────────────────────

    def is_pinned(self, key: str) -> bool:
        return self._chosen.get(key, self._defaults.get(key, self._extras[key].pinned))

    def is_pinned_by_author(self, key: str) -> bool:
        """What :meth:`is_pinned` is until the user chooses anything"""
        return self._extras[key].pinned

    def get_action(self, key: str) -> QtGui.QAction:
        """The action of an extra: its text and its icon tell what it is"""
        return self._extras[key].action

    def set_default_pins(self, pins: dict[str, bool]) -> None:
        """Pin or unpin the extras in *pins* where the user has not chosen otherwise for this very toolbar; the others
        are as their author wants"""
        self._defaults = {key: bool(pinned) for key, pinned in pins.items()}
        self._refresh()

    def own_pins(self) -> dict[str, bool]:
        """The pins the user chose for this toolbar only"""
        return dict(self._chosen)

    def reset_pins(self) -> None:
        """Forget the pins the user chose for this toolbar only"""
        self.restore_pins({})
        self.pins_reset.emit()

    def is_shown(self, key: str) -> bool:
        """True if the toolbar shows it"""
        extra = self._extras[key]
        checked = extra.show_when_checked and extra.action.isChecked()
        return extra.action.isVisible() and (checked or (self.is_pinned(key) and key not in self._folded))

    def set_pinned(self, key: str, pinned: bool) -> None:
        """As the user does with the pin of the menu"""
        if key not in self._extras:
            raise KeyError(f'{key} is not one of the extras: {self.keys()}')
        if pinned != self.is_pinned(key):
            self._chosen[key] = pinned
            self._refresh()
            self.pin_changed.emit(key, pinned)

    def restore_pins(self, pins: dict[str, bool]) -> None:
        """Set the pins the user chose earlier; the extras not in *pins* keep their default one"""
        self._chosen = {key: bool(pinned) for key, pinned in pins.items()}
        self._refresh()

    # ── Room ─────────────────────────────────────────────────────────────────

    def folded_width(self) -> int:
        """The width the folded extras would take on the toolbar"""
        return sum(self._width_of(key) for key in self._folded if self._can_fold(key))

    def foldable_width(self) -> int:
        """The width of all the pinned extras :meth:`fold` can put in the menu, those already there included"""
        return sum(self._width_of(key) for key in self._extras
                   if self.is_pinned(key) and self._can_fold(key))

    def fold(self, missing: int) -> None:
        """Keep in the menu only as many pinned extras as needed, from the last one, to free *missing* pixels of the
        toolbar showing them all; none if it is not positive"""
        folded = set()
        for key in reversed(self._extras):
            if missing <= 0:
                break
            if self.is_pinned(key) and self._can_fold(key):
                folded.add(key)
                missing -= self._width_of(key)
        if folded != self._folded:
            self._folded = folded
            self._update_toolbar()  # layout_changed is not emitted: whoever folds them knows

    def _width_of(self, key: str) -> int:
        """What an extra takes on the toolbar, the space before it included"""
        return self._extras[key].button.sizeHint().width() + max(self.toolbar.layout().spacing(), 0)

    def _can_fold(self, key: str) -> bool:
        extra = self._extras[key]
        return extra.action.isVisible() and not (extra.show_when_checked and extra.action.isChecked())

    # ── Display ──────────────────────────────────────────────────────────────

    @QtCore.Slot()
    def _refresh(self) -> None:
        if self._update_toolbar():
            self.layout_changed.emit()

    def _update_toolbar(self) -> bool:
        """Show what is to be; True if that changed the toolbar"""
        changed = False
        try:
            self._take_widgets_back(only_shown=True)
            for key, extra in self._extras.items():
                if extra.place.isVisible() != self.is_shown(key):
                    extra.place.setVisible(self.is_shown(key))
                    changed = True
            self._more_place.setVisible(any(extra.action.isVisible() for extra in self._extras.values()))
        except RuntimeError:  # the toolbar was deleted before an action
            return False
        return changed

    @QtCore.Slot()
    def _take_widgets_back(self, only_shown: bool = False) -> None:
        """Put the widgets lent to the menu back in their room on the toolbar"""
        for key, extra in self._extras.items():
            if extra.widget is not None and extra.widget.parent() is not extra.button and (
                    not only_shown or self.is_shown(key)):
                extra.button.layout().addWidget(extra.widget)

    @QtCore.Slot()
    def _fill_menu(self) -> None:
        self._take_widgets_back()  # clearing the menu deletes what is in it
        self.menu.clear()
        for key, extra in self._extras.items():
            if not extra.action.isVisible():
                continue
            entry = QtWidgets.QWidgetAction(self.menu)
            entry.setDefaultWidget(self._menu_row(key, extra))
            self.menu.addAction(entry)
            if isinstance(extra.button, ActionGroupButton) and not self.is_shown(key):
                group = extra.button.action_group
                for name in group.keys():
                    self.menu.addAction(group.get_entry(name))
                self.menu.addSeparator()
        if self.customize is not None:
            self.menu.addSeparator()
            self.menu.addAction('Customize layout…').triggered.connect(lambda *_: self.customize())

    def _menu_row(self, key: str, extra: _Extra) -> QtWidgets.QWidget:
        row = QtWidgets.QWidget(self.menu)
        layout = QtWidgets.QHBoxLayout(row)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(2)
        if extra.widget is not None:
            label = QtWidgets.QLabel(extra.action.text())
            label.setIndent(4)
            layout.addWidget(label, 1)
            if not self.is_shown(key):
                layout.addWidget(extra.widget)
        else:
            button = ToolButtonIcon(parent=row)
            button.setDefaultAction(extra.action)
            button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
            button.clicked.connect(self.menu.close)
            layout.addWidget(button)
        pin = ToolButtonIcon(icon_name=pin_icon(self.is_pinned(key)), checkable=True, parent=row)
        pin.setObjectName(f'pin_{key}')
        pin.setChecked(self.is_pinned(key))
        pin.setToolTip('Unpin: in this menu only' if self.is_pinned(key) else 'Pin on the toolbar')
        pin.toggled.connect(lambda pinned, key=key, pin=pin: self._on_pin(key, pin, pinned))
        layout.addWidget(pin)
        return row

    def _on_pin(self, key: str, pin: ToolButtonIcon, pinned: bool) -> None:
        pin.setIcon(pin_icon(pinned))
        pin.setToolTip('Unpin: in this menu only' if pinned else 'Pin on the toolbar')
        self.set_pinned(key, pinned)
