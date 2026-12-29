"""Lining up the widgets of several toolbars stacked on each other, as the columns of a table"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional

from qtpy import QtCore, QtWidgets

__all__ = ['BlankCell', 'line_up']

MAX_WIDTH = 16777215  # Qt's QWIDGETSIZE_MAX: no limit


class BlankCell(QtWidgets.QWidget):
    """What a toolbar has in a column it does not use: blank, as wide as the column (see :func:`line_up`)"""

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(0, 0)


def line_up(rows: Iterable[Mapping[str, Optional[QtWidgets.QWidget]]]) -> None:
    """Give the widgets of each column the same width, the one of the widest

    A column where every row has a :class:`BlankCell` takes no room.

    Parameters
    ----------
    rows: iterable of dict
        for each row, its widget in each column, by the name of the column; None for no widget
    """
    columns: dict[str, list[QtWidgets.QWidget]] = {}
    for row in rows:
        for name, widget in row.items():
            if widget is not None:
                columns.setdefault(name, []).append(widget)
    for widgets in columns.values():
        for widget in widgets:
            widget.setMinimumWidth(0)
            widget.setMaximumWidth(MAX_WIDTH)
        width = max(widget.sizeHint().width() for widget in widgets)
        for widget in widgets:
            widget.setFixedWidth(width)
