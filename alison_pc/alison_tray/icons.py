"""Programmatic tray icon generator for SCP-2565 tool."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap


def create_tray_icon(mode: str = "normal") -> QIcon:
    """Create a 64x64 SCP-styled tray icon for 'normal', 'watching', or 'flash'."""
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    if mode == "watching":
        bg = QColor("#240B0E")
        ring = QColor("#F85149")
        accent = QColor("#FF7B72")
        text_color = QColor("#FFA198")
    elif mode == "flash":
        bg = QColor("#10301C")
        ring = QColor("#56D364")
        accent = QColor("#7EE787")
        text_color = QColor("#FFFFFF")
    else:
        bg = QColor("#0D1117")
        ring = QColor("#39D353")
        accent = QColor("#58A6FF")
        text_color = QColor("#E6EDF3")

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    # Base circle
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(bg)
    painter.drawEllipse(QRectF(2, 2, size - 4, size - 4))

    # Outer containment ring with three SCP-inspired notches
    outer_rect = QRectF(5, 5, size - 10, size - 10)
    pen = QPen(ring, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for deg in (30, 150, 270):
        painter.drawArc(outer_rect, deg * 16, 86 * 16)

    # Three inward tick marks
    center = size / 2.0
    painter.setPen(QPen(accent, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for angle_deg in (90, 210, 330):
        rad = math.radians(angle_deg)
        p1 = QPointF(center + math.cos(rad) * 26.5, center - math.sin(rad) * 26.5)
        p2 = QPointF(center + math.cos(rad) * 20.5, center - math.sin(rad) * 20.5)
        painter.drawLine(p1, p2)

    # Center "AE" monogram
    font = QFont("Consolas", 17, QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(text_color)
    painter.drawText(QRectF(0, 1, size, size), Qt.AlignmentFlag.AlignCenter, "AE")

    painter.end()
    return QIcon(pixmap)
