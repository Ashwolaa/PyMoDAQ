# -*- coding: utf-8 -*-
"""
Created the 29/07/2022

@author: Sebastien Weber
"""

from qtpy import QtWidgets, QtCore, QtGui
from pymodaq_gui.utils.styling import create_font


class ElidedLabel(QtWidgets.QLabel):
    """A one line label that ends with ``…`` when it is given less room than its text needs, its tooltip then starting
    with the whole text

    It can also show a *state* after its text, in plain font (see :meth:`set_state`), always whole: only the text is
    shortened. :meth:`text` stays the text alone. Its size hint is the one of everything; whoever places it chooses
    how narrow it may get, see :meth:`width_for`.
    """
    STATE_SEPARATOR = ' · '

    def __init__(self, *args, **kwargs):
        self._state: str | None = None
        self._states: list[str] = []
        super().__init__(*args, **kwargs)

    @property
    def state(self) -> str | None:
        return self._state

    def set_state(self, state: str | None, states: list[str] = ()) -> None:
        """Show *state* after the text; None for none

        *states*, those it may take: the room of the widest is always reserved, so the label does not change its width
        with its state.
        """
        self._state = state
        if state is None or states:
            self._states = list(states)
        self.updateGeometry()
        self.update()

    def _state_font(self) -> QtGui.QFont:
        font = QtGui.QFont(self.font())
        font.setBold(False)
        font.setItalic(False)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * 0.8)
        return font

    def _state_width(self) -> int:
        if self._state is None:
            return 0
        metrics = QtGui.QFontMetrics(self._state_font())
        return max(metrics.horizontalAdvance(self.STATE_SEPARATOR + state) for state in [self._state, *self._states])

    def sizeHint(self) -> QtCore.QSize:
        self.ensurePolished()  # a style sheet may change the font
        hint = super().sizeHint()
        # not that of QLabel, never less than the minimum width it had, even one it no longer has
        margins = self.contentsMargins()
        hint.setWidth(self.fontMetrics().horizontalAdvance(self.text()) + margins.left() + margins.right()
                      + 2 * self.margin() + self._state_width())
        return hint

    def width_for(self, n_chars: int) -> int:
        """The width showing about *n_chars* characters of the text, and the state; not more than it needs"""
        width = self.fontMetrics().averageCharWidth() * n_chars + self._state_width()
        return min(width, self.sizeHint().width())

    def is_elided(self) -> bool:
        return self.width() < self.sizeHint().width()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        if self._state is None and not self.is_elided():
            super().paintEvent(event)
            return
        rect = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), QtCore.Qt.TextElideMode.ElideRight,
                                             max(rect.width() - self._state_width(), 0))
        painter = QtGui.QPainter(self)
        flags = int(QtCore.Qt.AlignmentFlag.AlignLeft.value | QtCore.Qt.AlignmentFlag.AlignVCenter.value)
        self.style().drawItemText(painter, rect, flags, self.palette(), self.isEnabled(), text, self.foregroundRole())
        if self._state is not None:
            painter.setFont(self._state_font())
            rect.setLeft(rect.left() + self.fontMetrics().horizontalAdvance(text))
            self.style().drawItemText(painter, rect, flags, QtWidgets.QApplication.palette(), self.isEnabled(),
                                      self.STATE_SEPARATOR + self._state, QtGui.QPalette.ColorRole.WindowText)

    def event(self, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.Type.ToolTip and self.is_elided():
            QtWidgets.QToolTip.showText(event.globalPos(), '\n'.join(
                dict.fromkeys(filter(None, (self.text(), self.toolTip())))), self)  # once, if they are the same
            return True
        return super().event(event)


class LabelWithFont(QtWidgets.QLabel):

    def __init__(self, text: str = '', *args,
                 font_name=None, font_size=None, isbold=False,
                 isitalic=False, color: QtGui.QColor=None, **kwargs):
        super().__init__(text, *args, **kwargs)

        font = create_font(font_name, font_size, isbold, isitalic)
        self.setFont(font)
        if color is not None:
            self.set_color(color)

    def set_color(self, color: QtGui.QColor):
        self.setStyleSheet(f'color: #{hex(color.rgb())[2:]}')


class ElidedLabelWithFont(ElidedLabel):
    """A :class:`LabelWithFont` that can be narrower than its text, see :class:`ElidedLabel`

    Not deriving from both: PySide6 would then not call the ``paintEvent`` of the second one.
    """

    def __init__(self, text: str = '', *args, font_name=None, font_size=None, isbold=False, isitalic=False, **kwargs):
        super().__init__(text, *args, **kwargs)
        self.setFont(create_font(font_name, font_size, isbold, isitalic))

    def set_color(self, color: QtGui.QColor):
        self.setStyleSheet(f'color: {color.name()}')
