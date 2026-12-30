"""The icons telling what a row of the compact docks stands for, where its full name has no room

An icon is a base, telling whether the row reads (a screen) or sets (a slider), completed by a drawing of what is
read or set: a point, a curve, pixels, layers, or a switch for a state.

They are painted, not taken from the Material icons, which have no such family. The coordinates are those of a
24 x 24 grid, as the Material icons'.
"""
from __future__ import annotations

from typing import Callable
from weakref import WeakMethod

from pymodaq_utils.enums import StrEnum

from qtpy.QtCore import QObject, QPointF, QRectF, Qt, Slot
from qtpy.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from qtpy.QtWidgets import QWidget

from pymodaq_gui.qt_utils import theme_signaller
from pymodaq_gui.utils.styling import ThemeColor, create_color, create_icon

__all__ = ['Kind', 'ThemeFollower', 'kind_icon']

GRID = 24
PIXELS = 96  # drawn large, scaled down by the icon
PEN_WIDTH = 1.8
SCREEN_ROOM = QRectF(6.5, 7, 11, 10)  # where the drawing goes on each base
SLIDER_ROOM = QRectF(5.5, 2, 13, 13)


class Kind(StrEnum):
    """What a row reads or sets"""
    NUMBER = 'number'
    CURVE = 'curve'
    IMAGE = 'image'
    ND = 'nd'
    STATE = 'state'

    @classmethod
    def from_dim(cls, dim: str) -> 'Kind':
        """The kind of data of dimension *dim*: '0', '1', '2' or 'N'"""
        return {'0': cls.NUMBER, '1': cls.CURVE, '2': cls.IMAGE}.get(dim, cls.ND)


class ThemeFollower(QObject):
    """Calls *refresh*, a method, each time the theme changes, as long as *widget* exists: a :func:`kind_icon` is painted
    in the colours of the theme it was made under. The object of the method is held weakly"""

    def __init__(self, widget: QWidget, refresh: Callable[[], None]) -> None:
        super().__init__(widget)
        self._refresh = WeakMethod(refresh)
        theme_signaller.theme_changed.connect(self._on_theme_changed)

    @Slot(object)
    def _on_theme_changed(self, _theme: object = None) -> None:
        refresh = self._refresh()
        if refresh is not None:
            refresh()


def kind_icon(kind: Kind, is_control: bool = False, icon: str = '') -> QIcon:
    """The icon of a row

    Parameters
    ----------
    kind: Kind
        what it reads or sets
    is_control: bool
        True if it sets it: a slider, magenta; otherwise a screen, blue
    icon: str
        drawn on the base instead of the kind, anything :func:`~pymodaq_gui.utils.styling.create_icon` accepts
    """
    color = QColor(create_color(ThemeColor.MAGENTA if is_control else ThemeColor.BLUE))
    pixmap = QPixmap(PIXELS, PIXELS)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.scale(PIXELS / GRID, PIXELS / GRID)
    pen = QPen(color, PEN_WIDTH)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if is_control:
        painter.drawLine(QPointF(2, 20), QPointF(22, 20))
        painter.setBrush(color)
        painter.drawEllipse(QPointF(15, 20), 2.3, 2.3)
        painter.setBrush(Qt.BrushStyle.NoBrush)
    else:
        painter.drawRoundedRect(QRectF(2, 3, 20, 18), 2.5, 2.5)
    room = SLIDER_ROOM if is_control else SCREEN_ROOM
    if icon:
        drawing = _tinted(create_icon(icon), color)
        painter.drawPixmap(room, drawing, QRectF(drawing.rect()))
    else:
        _draw(painter, kind, room, color)
    painter.end()
    return QIcon(pixmap)


def _tinted(icon: QIcon, color: QColor) -> QPixmap:
    pixmap = icon.pixmap(PIXELS, PIXELS)
    if pixmap.isNull():
        return pixmap
    painter = QPainter(pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), color)
    painter.end()
    return pixmap


def _draw(painter: QPainter, kind: Kind, room: QRectF, color: QColor) -> None:
    """Draw *kind* in *room*, with the pen of the painter for what is not filled"""
    def at(x: float, y: float) -> QPointF:
        """The point at these fractions of the room"""
        return QPointF(room.left() + x * room.width(), room.top() + y * room.height())

    if kind == Kind.NUMBER:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        radius = 0.26 * room.width()
        painter.drawEllipse(at(0.5, 0.5), radius, radius)
    elif kind == Kind.CURVE:  # a peak
        path = QPainterPath(at(0, 0.88))
        path.cubicTo(at(0.35, 0.88), at(0.3, 0.05), at(0.5, 0.05))
        path.cubicTo(at(0.7, 0.05), at(0.65, 0.88), at(1, 0.88))
        painter.drawPath(path)
    elif kind == Kind.IMAGE:  # pixels, two bright ones
        painter.setPen(Qt.PenStyle.NoPen)
        for x, y, alpha in ((0, 0, 1), (0.58, 0, 0.45), (0, 0.58, 0.45), (0.58, 0.58, 1)):
            shade = QColor(color)
            shade.setAlphaF(alpha)
            painter.setBrush(shade)
            painter.drawRect(QRectF(at(x, y), at(x + 0.42, y + 0.42)))
    elif kind == Kind.ND:  # a pile of layers
        painter.drawPolygon(QPolygonF([at(0.5, 0), at(1, 0.28), at(0.5, 0.56), at(0, 0.28)]))
        painter.drawPolyline(QPolygonF([at(0, 0.62), at(0.5, 0.92), at(1, 0.62)]))
    else:  # a switch
        radius = 0.25 * room.height()
        painter.drawRoundedRect(QRectF(at(0, 0.25), at(1, 0.75)), radius, radius)
        painter.setBrush(color)
        painter.drawEllipse(at(0.74, 0.5), 0.1 * room.width(), 0.1 * room.width())
