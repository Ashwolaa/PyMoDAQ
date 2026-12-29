"""Lining up the widgets of several toolbars stacked on each other, as the columns of a table"""
from __future__ import annotations

from typing import Collection, Iterable, Mapping, Optional

from qtpy import QtCore, QtWidgets

__all__ = ['BlankCell', 'line_up', 'release', 'set_column_width', 'shrink_column', 'spare_width']

MAX_WIDTH = 16777215  # Qt's QWIDGETSIZE_MAX: no limit
COLUMN_WIDTH, COLUMN_MINIMUM = 'column_width', 'column_minimum'  # the Qt properties set_column_width sets


class BlankCell(QtWidgets.QWidget):
    """What a toolbar has in a column it does not use: blank, as wide as the column (see :func:`line_up`)"""

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(0, 0)

    def minimumSizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(0, 0)


def set_column_width(widget: QtWidgets.QWidget, width: int, minimum: Optional[int] = None) -> None:
    """Have *widget* ask its column for *width* pixels, instead of for its size hint: for one whose hint follows what it
    shows, as the text of a label. *minimum* is how narrow :func:`shrink_column` may make it, by default its minimum size
    hint"""
    set_property = QtCore.QObject.setProperty  # that of Qt: pyqtgraph's SpinBox has another one
    set_property(widget, COLUMN_WIDTH, width)
    if minimum is not None:
        set_property(widget, COLUMN_MINIMUM, minimum)


def _wanted_width(widget: QtWidgets.QWidget) -> int:
    width = widget.property(COLUMN_WIDTH)
    return widget.sizeHint().width() if width is None else int(width)


def release(widgets: Iterable[Optional[QtWidgets.QWidget]]) -> None:
    """Let widgets lined up earlier have the width they want"""
    for widget in widgets:
        if widget is not None:
            widget.setMinimumWidth(0)
            widget.setMaximumWidth(MAX_WIDTH)


def line_up(rows: Iterable[Mapping[str, Optional[QtWidgets.QWidget]]], hidden: Collection[str] = ()) -> None:
    """Give the widgets of each column the same width, the one of the widest

    A column where every row has a :class:`BlankCell` takes no room.

    Parameters
    ----------
    rows: iterable of dict
        for each row, its widget in each column, by the name of the column; None for no widget
    hidden: collection of str
        the columns the user does not want: without any width. Their widgets are not hidden, as whether they are visible
        is for their row to say; :func:`release` gives them their width back
    """
    columns: dict[str, list[QtWidgets.QWidget]] = {}
    for row in rows:
        for name, widget in row.items():
            if widget is not None:
                columns.setdefault(name, []).append(widget)
    for name, widgets in columns.items():
        release(widgets)
        width = 0 if name in hidden else max(_wanted_width(widget) for widget in widgets)
        for widget in widgets:
            widget.setFixedWidth(width)


def spare_width(widgets: Iterable[QtWidgets.QWidget]) -> int:
    """How much narrower :func:`shrink_column` could still make a column, lined up"""
    widgets = list(widgets)
    if not widgets:
        return 0
    minimums = [widget.property(COLUMN_MINIMUM) for widget in widgets]
    minimum = max(widget.minimumSizeHint().width() if value is None else int(value)
                  for widget, value in zip(widgets, minimums))
    return max(widgets[0].minimumWidth() - minimum, 0)  # all have the same width, fixed by line_up


def shrink_column(widgets: Iterable[QtWidgets.QWidget], missing: int) -> int:
    """Make a column, lined up, narrower by *missing* pixels, or by as much as its widgets allow

    Returns
    -------
    int
        the pixels still missing
    """
    widgets = list(widgets)
    freed = min(max(missing, 0), spare_width(widgets))
    if freed:
        for widget in widgets:
            widget.setFixedWidth(widget.minimumWidth() - freed)
    return missing - freed
