"""Making rows of buttons and values fit the width they are given: those of the compact docks, of a device, or the
toolbar of a module shown on its own."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from qtpy import QtCore, QtWidgets

from pymodaq_utils.config import GlobalConfig

from pymodaq_gui.managers.toolbar_extras import ToolbarExtras
from pymodaq_gui.qt_utils import toolbar_style_signaller
from pymodaq_gui.utils.widgets.label import ElidedLabel
from pymodaq_gui.utils.widgets.toolbar_columns import line_up, shrink_column, spare_width

__all__ = ['Row', 'RowFitter', 'fit_rows', 'unfold_rows']

# narrowed for want of room, in this order
SHRINKING_COLUMNS = ('slider', 'value', 'setpoint')
EXTRA_COLUMNS = ('relative_move', 'second_setpoint')  # extras having a column, the first one folded first
config = GlobalConfig()


@dataclass
class Row:
    """A row, as :func:`fit_rows` sees it"""
    toolbar: QtWidgets.QToolBar
    columns: dict[str, Optional[QtWidgets.QWidget]] = field(default_factory=dict)  # see line_up
    extras: Optional[ToolbarExtras] = None


def _name_min_chars() -> int:
    """How short the names of the rows may get, in characters"""
    try:
        return max(int(config('pymodaq', 'compact_dock', 'name_min_chars')), 1)
    except Exception:  # no configuration, or edited by hand
        return 12


def _fixed_width(row: Row) -> int:
    """The width of the row as it is, without what can be folded; the cells of the extras having one are closed"""
    row.toolbar.layout().invalidate()  # not done by its widgets while it is not shown
    width = row.toolbar.sizeHint().width()
    if row.extras is not None:
        width -= sum(row.extras.width_of(key) for key in row.extras.keys()
                     if key not in EXTRA_COLUMNS and row.extras.is_shown(key) and not row.extras.must_stay(key))
    return width


def unfold_rows(rows: list[Row]) -> None:
    """Show all the pinned extras of the rows, whatever their room"""
    for row in rows:
        if row.extras is not None:
            row.extras.fold(0)


def fit_rows(rows: list[Row], available: int) -> int:
    """Make rows, lined up, fit a width of *available* pixels, one thing after the other, until they do: shorten their
    names, all by as much; put in the ``⋯`` menu, starting from the end, the extras of the rows too long, then the
    relative moves and the second setpoints of all; narrow the columns of the values. The rest stays in place.

    Returns
    -------
    int
        the width of what stays: given less, the end of the rows is hidden
    """
    if not rows:
        return 0
    columns = {column: [row.columns[column] for row in rows if row.columns.get(column) is not None]
               for column in ('name', *SHRINKING_COLUMNS, *EXTRA_COLUMNS)}
    line_up([{column: row.columns.get(column) for column in SHRINKING_COLUMNS} for row in rows])
    for column in EXTRA_COLUMNS:
        for cell in columns[column]:
            cell.setFixedWidth(0)
    names = [name for name in columns['name'] if isinstance(name, ElidedLabel)]
    width = max((name.sizeHint().width() for name in names), default=0)
    shortest = min(max((name.width_for(_name_min_chars()) for name in names), default=0), width)
    for name in names:
        name.setFixedWidth(width)

    # what each row takes: always, and with its extras
    all_extras = [row.extras for row in rows if row.extras is not None]
    fixed = [_fixed_width(row) for row in rows]
    outputs = [sum(row.extras.width_of(key) for key in row.extras.output_keys()
                   if row.extras.wants_room(key) and not row.extras.must_stay(key))
               if row.extras is not None else 0 for row in rows]
    wide = {key: max((extras.width_of(key) for extras in all_extras if extras.wants_room(key)), default=0)
            for key in EXTRA_COLUMNS}
    base = max(fixed)
    values = [columns[column] for column in SHRINKING_COLUMNS]
    minimum = max(base - (width - shortest) - sum(map(spare_width, values)), 0)

    everything = base + max(outputs) + sum(wide.values())
    shortened = max(min(width, width + available - everything), shortest)
    for name in names:
        name.setFixedWidth(shortened)
    available += width - shortened
    folded = set()
    for key in EXTRA_COLUMNS:
        if base + sum(wide[column] for column in EXTRA_COLUMNS if column not in folded) > available:
            folded.add(key)
    for column in EXTRA_COLUMNS:
        for cell in columns[column]:
            cell.setFixedWidth(0 if column in folded else wide[column])
    base_columns = sum(wide[column] for column in EXTRA_COLUMNS if column not in folded)
    for row, row_fixed, row_outputs in zip(rows, fixed, outputs):
        if row.extras is not None:
            row.extras.fold(row_fixed + base_columns + row_outputs - available, also=folded)
    missing = base + base_columns - available
    for widgets in values:
        missing = shrink_column(widgets, missing)
    return minimum


class RowFitter(QtCore.QObject):
    """Keeps rows lined up and fitting the width of the widget showing them (see :func:`fit_rows`), when it is resized,
    when the user pins an extra or when the buttons get their text. Whoever changes the rows calls :meth:`align`.

    Parameters
    ----------
    area: QWidget
        What shows the rows, as wide as they may be. Also the parent of the fitter
    rows: callable
        Returns the rows, as they are now
    can_fit: callable
        Whether to fit them now: False if they are not under each other, their extras are then all shown
    set_minimum: bool
        Never let *area* be narrower than what always stays on the rows: an actuator can always be stopped
    """

    def __init__(self, area: QtWidgets.QWidget, rows: Callable[[], list[Row]],
                 can_fit: Callable[[], bool] = lambda: True, set_minimum: bool = True) -> None:
        super().__init__(area)
        self._area = area
        self._rows = rows
        self._can_fit = can_fit
        self._set_minimum = set_minimum
        self._followed: list[ToolbarExtras] = []
        self._active = True
        self._fitted = False  # the widths of the rows are those given by fit_rows
        self._timer = QtCore.QTimer(self, singleShot=True, interval=0)
        # the buttons get their text, or lose it: lined up again once they all did
        self._timer.timeout.connect(self.align)
        toolbar_style_signaller.style_changed.connect(self.align_later)
        area.installEventFilter(self)

    def set_active(self, active: bool) -> None:
        """Leave the rows alone (not *active*), e.g. while another fitter has them"""
        self._active = active
        if active:
            self.align_later()

    @QtCore.Slot()
    def align(self) -> None:
        """Give each column a common width across all rows, then make the rows fit"""
        if not self._active:
            return
        rows = self._rows()
        line_up([row.columns for row in rows])
        for row in rows:
            if row.extras is not None and not any(row.extras is known for known in self._followed):
                self._followed.append(row.extras)
                row.extras.layout_changed.connect(self.align_later)
        self._fitted = True  # lined up as they were folded: to do again if they are not to be fitted
        self.fit()

    @QtCore.Slot()
    def align_later(self, *_) -> None:
        self._timer.start()

    def fit(self) -> None:
        """Make the rows, lined up, fit the width of the area"""
        if not self._active:
            return
        rows = self._rows()
        if not rows or not self._can_fit():
            unfold_rows(rows)
            if self._fitted:  # give back what was narrowed or closed
                line_up([row.columns for row in rows])
            self._fitted = False
            minimum = 0
        else:
            self._fitted = True
            minimum = fit_rows(rows, self._area.width())
        if self._set_minimum:
            self._area.setMinimumWidth(minimum)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if (event.type() == QtCore.QEvent.Type.Resize and watched is self._area
                and event.size().width() != event.oldSize().width()):
            self.fit()
        return super().eventFilter(watched, event)
