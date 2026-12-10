"""Tray & window icon loader using bundled Tita pixel art with fallback orbment icon."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap

from kiseki_core import get_resource_path


def _create_fallback_orbment_icon(mode: str = "normal") -> QIcon:
    """Fallback 64x64 Orbal-styled icon when assets/app.png is unavailable."""
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    if mode == "watching":
        bg = QColor("#280D12")
        ring = QColor("#F85149")
        accent = QColor("#FF7B72")
        text_color = QColor("#FFA198")
    elif mode == "flash":
        bg = QColor("#142B1D")
        ring = QColor("#E3B341")
        accent = QColor("#7EE787")
        text_color = QColor("#FFFFFF")
    elif mode == "working":
        bg = QColor("#0D2235")
        ring = QColor("#58A6FF")
        accent = QColor("#E3B341")
        text_color = QColor("#E6EDF3")
    else:
        bg = QColor("#0B0F17")
        ring = QColor("#E3B341")
        accent = QColor("#58A6FF")
        text_color = QColor("#F5E6C4")

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(bg)
    painter.drawEllipse(QRectF(2, 2, size - 4, size - 4))

    outer_rect = QRectF(5, 5, size - 10, size - 10)
    pen = QPen(ring, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for deg in (25, 115, 205, 295):
        painter.drawArc(outer_rect, deg * 16, 56 * 16)

    center = size / 2.0
    painter.setPen(QPen(accent, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for angle_deg in (45, 135, 225, 315):
        rad = math.radians(angle_deg)
        p1 = QPointF(center + math.cos(rad) * 26.5, center - math.sin(rad) * 26.5)
        p2 = QPointF(center + math.cos(rad) * 21.0, center - math.sin(rad) * 21.0)
        painter.drawLine(p1, p2)

    font = QFont("Microsoft YaHei UI", 19, QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(text_color)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "轨")

    painter.end()
    return QIcon(pixmap)


def create_tray_icon(mode: str = "normal") -> QIcon:
    """Create a 64x64 QIcon using the bundled Tita pixel sprite with state badge."""
    asset_path = get_resource_path("assets/app.png")
    sprite = QPixmap(str(asset_path)) if asset_path.exists() else QPixmap()
    if sprite.isNull():
        return _create_fallback_orbment_icon(mode)

    size = 64
    canvas = QPixmap(size, size)
    canvas.fill(Qt.GlobalColor.transparent)

    scaled = sprite.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    painter = QPainter(canvas)
    x = (size - scaled.width()) // 2
    y = (size - scaled.height()) // 2
    painter.drawPixmap(x, y, scaled)

    badge_color: QColor | None = None
    if mode == "watching":
        badge_color = QColor("#F85149")
    elif mode == "flash":
        badge_color = QColor("#7EE787")
    elif mode == "working":
        badge_color = QColor("#58A6FF")

    if badge_color is not None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor("#0B0F17"), 2.5))
        painter.setBrush(badge_color)
        painter.drawEllipse(QRectF(size - 20, size - 20, 17, 17))

    painter.end()
    return QIcon(canvas)
