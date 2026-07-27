"""
gui/canvas.py  –  Engauge Digitizer Python Port
Bild-Canvas mit Zoom, Pan, Punkt-Digitalisierung und Fit-Kurven-Overlay
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
import math
from typing import Callable, List, Optional

from PyQt6.QtCore import Qt, QPoint, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import (QBrush, QColor, QCursor, QFont, QMouseEvent, QPainter,
                          QPainterPath, QPen, QPixmap, QWheelEvent)
from PyQt6.QtWidgets import (QGraphicsScene, QGraphicsView,
                              QGraphicsPixmapItem, QMenu)

from .i18n import tr


class DigitizeMode(Enum):
    SELECT      = auto()
    AXIS        = auto()   # Achsenpunkte setzen
    CURVE       = auto()   # Kurven-Punkte setzen
    SEGMENT     = auto()   # Segment-Modus
    POINT_MATCH = auto()   # Punkt-Abgleich (FFT-Korrelation)


# Farben und Groessen der Punkt-Marker
AXIS_COLOR     = QColor(255, 0,   0)    # Rot fuer Achsenpunkte
CURVE_COLOR    = QColor(0,   0, 255)    # Blau fuer Kurvenpunkte
CANDIDATE_COLOR = QColor(255, 200, 0)   # Gelb fuer Punkt-Match-Kandidat
POINT_RADIUS   = 6
CROSSHAIR_SIZE = 15
MIN_ZOOM_FACTOR = 0.05
MAX_ZOOM_FACTOR = 50.0

# Farb-Palette fuer Fit-Kurven
FIT_CURVE_COLORS = [
    QColor(220, 60,  60),     # Rot
    QColor(30,  140, 220),    # Blau
    QColor(40,  180, 40),     # Gruen
    QColor(180, 100, 220),    # Lila
    QColor(220, 150, 30),     # Orange
    QColor(30,  180, 180),    # Tuerkis
    QColor(180, 60,  120),    # Pink
    QColor(100, 100, 100),    # Grau
]


@dataclass
class FitCurveOverlay:
    """Daten fuer eine Fit-Kurve zum Zeichnen auf dem Canvas."""
    name:       str                        # Kurvenname + Strategie
    evaluate:   Callable[[float], float]   # f(graph_x) -> graph_y
    color:      QColor
    x_min:      float                      # Graph-X-Bereich
    x_max:      float
    n_samples:  int = 200                  # Anzahl Stuetzpunkte
    pen_style:  Qt.PenStyle = Qt.PenStyle.SolidLine
    clip_to_image: bool = False
    show_in_legend: bool = True
    log_x_sampling: bool = False
    reverse_sampling: bool = False
    stop_after_exit: bool = False


class PointMarker:
    """Repraesentiert einen visuellen Punkt-Marker auf dem Canvas."""
    def __init__(self, x: float, y: float,
                 color: QColor,
                 identifier: str = "",
                 label: str = "") -> None:
        self.x          = x
        self.y          = y
        self.color      = color
        self.identifier = identifier
        self.label      = label


class DigitizeCanvas(QGraphicsView):
    """
    Interaktiver Canvas fuer die Bild-Digitalisierung.
    Unterstuetzt Zoom (Mausrad), Pan (mittlere Maustaste), Punkt-Setzen
    und Fit-Kurven-Overlay.
    """

    # Signale
    axis_point_clicked    = pyqtSignal(float, float)   # Screen x, y
    curve_point_clicked   = pyqtSignal(float, float)
    segment_point_clicked = pyqtSignal(float, float)
    point_right_clicked   = pyqtSignal(str)             # Identifier
    point_edit_requested  = pyqtSignal(str)             # Identifier (Doppelklick)
    point_drag_finished   = pyqtSignal(str, float, float)  # Identifier, new_sx, new_sy
    cursor_moved          = pyqtSignal(float, float)    # Screen x, y
    point_match_clicked   = pyqtSignal(float, float)    # Screen x, y (Sample-Klick)
    point_match_accept    = pyqtSignal()                 # Kandidat annehmen (Pfeil rechts)
    point_match_reject    = pyqtSignal()                 # Kandidat ablehnen (Leertaste)
    point_match_cancel    = pyqtSignal()                 # Abgleich beenden (Escape)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._filtered_overlay_item: Optional[QGraphicsPixmapItem] = None
        self._markers: List[PointMarker] = []
        self._fit_overlays: List[FitCurveOverlay] = []
        self._graph_to_screen: Optional[Callable] = None  # (gx, gy) -> (sx, sy)
        self._mode = DigitizeMode.SELECT
        self._zoom_factor = 1.0
        self._pan_start: Optional[QPoint] = None
        self._pan_button: Optional[Qt.MouseButton] = None  # Welche Taste den Pan ausloeste

        # Drag-Zustand
        self._drag_marker: Optional[PointMarker] = None
        self._drag_active: bool = False

        # View-Einstellungen
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        # Der Mausrad-Zoom wird explizit am Cursor verankert. Das vermeidet
        # den Qt-Sprung, sobald bei kleinen Bildern erstmals Scrollleisten
        # entstehen.
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setMouseTracking(True)

    # ── Oeffentliche API ────────────────────────────────────────────────

    def set_image(self, pixmap: QPixmap) -> None:
        """Setzt das Hintergrundbild."""
        self._scene.clear()
        self._filtered_overlay_item = None
        self._markers.clear()
        self._fit_overlays.clear()
        self._pixmap_item = self._scene.addPixmap(pixmap)
        image_rect = QRectF(pixmap.rect())
        self._scene.setSceneRect(image_rect)
        self.setSceneRect(image_rect)
        # Das Navigationsrechteck benoetigt bei jedem geladenen Bild beide
        # Scrollleisten. Ihre Breite wird vor fitInView reserviert, damit der
        # Viewport nicht erst nachtraeglich schrumpft und das Bild abschneidet.
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.fitInView(image_rect, Qt.AspectRatioMode.KeepAspectRatio)
        self._zoom_factor = 1.0
        self._expand_navigation_rect()
        # Das vergroesserte Navigationsrechteck aktiviert Scrollleisten. Erst
        # mit deren finaler Viewport-Groesse ist das Bild wirklich vollstaendig
        # eingepasst; ein zweiter Fit verhindert abgeschnittene rechte/untere
        # Bildraender beim ersten Anzeigen.
        self.fitInView(image_rect, Qt.AspectRatioMode.KeepAspectRatio)
        self.centerOn(image_rect.center())

    def clear_image(self) -> None:
        """Entfernt Bild und alle davon abhaengigen Overlays/Zustaende."""
        self._scene.clear()
        self._filtered_overlay_item = None
        self._scene.setSceneRect(QRectF())
        self.setSceneRect(QRectF())
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._pixmap_item = None
        self._markers.clear()
        self._fit_overlays.clear()
        self._graph_to_screen = None
        self._drag_marker = None
        self._drag_active = False
        self.resetTransform()
        self._zoom_factor = 1.0
        self.viewport().update()

    def set_mode(self, mode: DigitizeMode) -> None:
        self._mode = mode
        match mode:
            case DigitizeMode.AXIS:
                self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
            case DigitizeMode.CURVE:
                self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
            case DigitizeMode.SEGMENT:
                self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
            case DigitizeMode.POINT_MATCH:
                self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
            case _:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))

    def add_marker(self, marker: PointMarker) -> None:
        self._markers.append(marker)
        self.viewport().update()

    def update_marker_pos(self, identifier: str, new_x: float, new_y: float) -> None:
        """Aktualisiert die Position eines Markers."""
        for m in self._markers:
            if m.identifier == identifier:
                m.x = new_x
                m.y = new_y
                break
        self.viewport().update()

    def remove_marker(self, identifier: str) -> bool:
        before = len(self._markers)
        self._markers = [m for m in self._markers if m.identifier != identifier]
        if len(self._markers) < before:
            self.viewport().update()
            return True
        return False

    def clear_markers(self) -> None:
        self._markers.clear()
        self.viewport().update()

    def set_filtered_overlay(self, mask_pixmap: Optional[QPixmap]) -> None:
        """Zeigt die gefilterte Schwarzweiss-Maske anstelle des Originalbilds."""
        if self._filtered_overlay_item is not None:
            if self._filtered_overlay_item.scene() is self._scene:
                self._scene.removeItem(self._filtered_overlay_item)
            self._filtered_overlay_item = None
        if mask_pixmap is not None:
            overlay = self._scene.addPixmap(mask_pixmap)
            # Volle Deckkraft ist fuer die Reglereinstellung entscheidend:
            # entfernte Rasterlinien duerfen nicht aus dem Originalbild durch
            # die Vorschau hindurchscheinen und den Eindruck verfaelschen.
            overlay.setOpacity(1.0)
            overlay._is_overlay = True
            self._filtered_overlay_item = overlay
        self.viewport().update()

    def set_graph_to_screen(self, fn: Optional[Callable]) -> None:
        """Setzt die Transformations-Funktion (graph_x, graph_y) -> (screen_x, screen_y)."""
        self._graph_to_screen = fn
        self._invalidate_foreground()

    def set_fit_overlays(self, overlays: List[FitCurveOverlay]) -> None:
        """Setzt alle Fit-Kurven-Overlays (ersetzt vorhandene)."""
        self._fit_overlays = list(overlays)
        self._invalidate_foreground()

    def add_fit_overlay(self, overlay: FitCurveOverlay) -> None:
        """Fuegt ein einzelnes Fit-Kurven-Overlay hinzu."""
        self._fit_overlays.append(overlay)
        self._invalidate_foreground()

    def clear_fit_overlays(self) -> None:
        self._fit_overlays.clear()
        self._invalidate_foreground()

    def _invalidate_foreground(self) -> None:
        """Verwirft einen eventuell zwischengespeicherten Overlay-Zustand."""
        self._scene.invalidate(
            self._scene.sceneRect(),
            QGraphicsScene.SceneLayer.ForegroundLayer,
        )
        self.viewport().update()

    # ── Events ────────────────────────────────────────────────────────

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._pixmap_item is None:
            return

        scene_pos = self.mapToScene(event.pos())
        sx, sy    = scene_pos.x(), scene_pos.y()

        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_start = event.pos()
            self._pan_button = Qt.MouseButton.MiddleButton
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            return

        if event.button() == Qt.MouseButton.RightButton:
            nearest = self._find_nearest_marker(sx, sy, radius=15)
            if nearest:
                self._show_context_menu(event.pos(), nearest)
            else:
                # Rechtsklick ins Leere: Pan starten
                self._pan_start = event.pos()
                self._pan_button = Qt.MouseButton.RightButton
                self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            return

        if event.button() == Qt.MouseButton.LeftButton:
            # Im SELECT-Modus: Drag starten
            if self._mode == DigitizeMode.SELECT:
                nearest = self._find_nearest_marker(sx, sy, radius=15)
                if nearest:
                    self._drag_marker = nearest
                    self._drag_active = False
                    self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
                    return

            # Digitalisierpunkte ausserhalb des Bildes sind ungueltig.
            rect = self._scene.sceneRect()
            if not (rect.left() <= sx < rect.right()
                    and rect.top() <= sy < rect.bottom()):
                return

            match self._mode:
                case DigitizeMode.AXIS:
                    self.axis_point_clicked.emit(sx, sy)
                case DigitizeMode.CURVE:
                    self.curve_point_clicked.emit(sx, sy)
                case DigitizeMode.SEGMENT:
                    self.segment_point_clicked.emit(sx, sy)
                case DigitizeMode.POINT_MATCH:
                    self.point_match_clicked.emit(sx, sy)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Doppelklick auf Punkt: Bearbeitung anfordern."""
        if self._pixmap_item is None:
            return
        scene_pos = self.mapToScene(event.pos())
        nearest = self._find_nearest_marker(scene_pos.x(), scene_pos.y(), radius=15)
        if nearest and nearest.identifier:
            self.point_edit_requested.emit(nearest.identifier)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._pan_start is not None:
            delta = event.pos() - self._pan_start
            self._pan_start = event.pos()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - delta.y())
            return

        # Drag-Marker verschieben
        if self._drag_marker is not None:
            self._drag_active = True
            scene_pos = self._bounded_scene_pos(self.mapToScene(event.pos()))
            self._drag_marker.x = scene_pos.x()
            self._drag_marker.y = scene_pos.y()
            self.viewport().update()
            return

        scene_pos = self.mapToScene(event.pos())
        self.cursor_moved.emit(scene_pos.x(), scene_pos.y())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        # Pan beenden (Mittel- oder Shift+Links)
        if (self._pan_start is not None
                and self._pan_button == event.button()):
            self._pan_start = None
            self._pan_button = None
            self.set_mode(self._mode)
            return

        if event.button() == Qt.MouseButton.LeftButton and self._drag_marker is not None:
            if self._drag_active:
                scene_pos = self._bounded_scene_pos(self.mapToScene(event.pos()))
                self._drag_marker.x = scene_pos.x()
                self._drag_marker.y = scene_pos.y()
                self.point_drag_finished.emit(
                    self._drag_marker.identifier, scene_pos.x(), scene_pos.y())
            self._drag_marker = None
            self._drag_active = False
            self.set_mode(self._mode)  # Cursor zuruecksetzen

        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Zoom mit Mausrad."""
        if self._pixmap_item is None:
            return
        vertical_delta = event.angleDelta().y()
        if vertical_delta == 0:
            # Hochaufloesende Touchpads liefern teilweise nur pixelDelta.
            # Ein rein horizontales Scroll-Ereignis darf den Zoom nicht aendern.
            vertical_delta = event.pixelDelta().y()
        if vertical_delta == 0:
            event.ignore()
            return
        factor = 1.15 if vertical_delta > 0 else 1.0 / 1.15
        new_zoom = min(
            MAX_ZOOM_FACTOR,
            max(MIN_ZOOM_FACTOR, self._zoom_factor * factor),
        )
        actual_factor = new_zoom / self._zoom_factor
        if actual_factor == 1.0:
            event.accept()
            return

        viewport_pos = event.position().toPoint()
        anchored_scene_pos = self.mapToScene(viewport_pos)
        self._zoom_factor = new_zoom
        self.scale(actual_factor, actual_factor)
        scene_pos_after_scale = self.mapToScene(viewport_pos)
        correction = scene_pos_after_scale - anchored_scene_pos
        self.translate(correction.x(), correction.y())
        event.accept()

    def resizeEvent(self, event) -> None:
        center = self.mapToScene(self.viewport().rect().center())
        super().resizeEvent(event)
        if self._pixmap_item is not None:
            self._expand_navigation_rect()
            self.centerOn(center)

    def _expand_navigation_rect(self) -> None:
        """Haelt Scrollreserven vor, ohne die gueltige Bildszene zu aendern."""
        image_rect = self._scene.sceneRect()
        if image_rect.isEmpty():
            return
        scale_x = abs(self.transform().m11())
        scale_y = abs(self.transform().m22())
        if scale_x <= 0.0 or scale_y <= 0.0:
            return
        base_width = self.viewport().width() / scale_x * self._zoom_factor
        base_height = self.viewport().height() / scale_y * self._zoom_factor
        pad_x = max(image_rect.width(), base_width) / MIN_ZOOM_FACTOR
        pad_y = max(image_rect.height(), base_height) / MIN_ZOOM_FACTOR
        target = image_rect.adjusted(-pad_x, -pad_y, pad_x, pad_y)
        current = self.sceneRect()
        self.setSceneRect(target if current.isEmpty() else current.united(target))

    def keyPressEvent(self, event) -> None:
        """Tastendruck im Point-Match-Modus:
        Pfeil rechts = Annehmen, Leertaste = Ablehnen, Escape = Beenden.
        """
        if self._mode == DigitizeMode.POINT_MATCH:
            if event.isAutoRepeat():
                return
            if event.key() == Qt.Key.Key_Right:
                self.point_match_accept.emit()
                return
            elif event.key() == Qt.Key.Key_Space:
                self.point_match_reject.emit()
                return
            elif event.key() == Qt.Key.Key_Escape:
                self.point_match_cancel.emit()
                return
        super().keyPressEvent(event)

    def _bounded_scene_pos(self, pos: QPointF) -> QPointF:
        """Begrenzt eine Position auf die Bildflaeche."""
        rect = self._scene.sceneRect()
        if rect.isEmpty():
            return pos
        right = max(rect.left(), rect.right() - 1e-9)
        bottom = max(rect.top(), rect.bottom() - 1e-9)
        return QPointF(
            min(max(pos.x(), rect.left()), right),
            min(max(pos.y(), rect.top()), bottom),
        )

    # ── Kontextmenue ───────────────────────────────────────────────────

    def _show_context_menu(self, pos: QPoint, marker: PointMarker) -> None:
        """Zeigt Kontextmenue fuer einen Punkt-Marker."""
        menu = QMenu(self)
        act_edit = menu.addAction(tr("Edit point..."))
        act_delete = menu.addAction(tr("Delete point"))
        action = menu.exec(self.mapToGlobal(pos))
        if action == act_delete:
            self.point_right_clicked.emit(marker.identifier)
        elif action == act_edit:
            self.point_edit_requested.emit(marker.identifier)

    # ── Zeichnen ───────────────────────────────────────────────────────

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        """Zeichnet Punkt-Marker und Fit-Kurven ueber das Bild."""
        super().drawForeground(painter, rect)

        # Fit-Kurven zeichnen
        if self._fit_overlays and self._graph_to_screen is not None:
            for overlay in self._fit_overlays:
                self._draw_fit_curve(painter, overlay)
            self._draw_fit_legend(painter, rect)

        # Punkt-Marker zeichnen
        for marker in self._markers:
            self._draw_marker(painter, marker)

    def _draw_marker(self, painter: QPainter, marker: PointMarker) -> None:
        pen   = QPen(marker.color, 2)
        brush = QBrush(QColor(marker.color.red(),
                               marker.color.green(),
                               marker.color.blue(), 120))

        painter.save()
        painter.setPen(pen)
        painter.setBrush(brush)

        x, y = marker.x, marker.y
        r    = POINT_RADIUS
        cs   = CROSSHAIR_SIZE

        # Kreuz (Subpixel-Praezision mit QPointF)
        painter.drawLine(QPointF(x - cs, y), QPointF(x + cs, y))
        painter.drawLine(QPointF(x, y - cs), QPointF(x, y + cs))
        # Kreis (Subpixel-Praezision mit QRectF)
        painter.drawEllipse(QRectF(x - r, y - r, r * 2, r * 2))

        # Highlight bei Drag
        if self._drag_marker is marker:
            painter.setPen(QPen(QColor(255, 255, 0), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(x - r - 3, y - r - 3,
                                       (r + 3) * 2, (r + 3) * 2))

        # Label
        if marker.label:
            painter.setPen(QPen(Qt.GlobalColor.black))
            painter.drawText(QPointF(x + r + 3, y - r), marker.label)

        painter.restore()

    def _draw_fit_curve(self, painter: QPainter, overlay: FitCurveOverlay) -> None:
        """Zeichnet eine Fit-Kurve als Linie auf dem Canvas."""
        if self._graph_to_screen is None:
            return

        painter.save()
        pen = QPen(overlay.color, 2, overlay.pen_style)
        painter.setPen(pen)

        x_range = overlay.x_max - overlay.x_min
        if (not math.isfinite(x_range) or x_range <= 0
                or overlay.n_samples < 1):
            painter.restore()
            return
        if (overlay.log_x_sampling
                and (overlay.x_min <= 0.0 or overlay.x_max <= 0.0)):
            painter.restore()
            return
        log_min = math.log(overlay.x_min) if overlay.log_x_sampling else 0.0
        log_range = (
            math.log(overlay.x_max) - log_min
            if overlay.log_x_sampling else 0.0
        )

        image_rect = None
        if overlay.clip_to_image and self._pixmap_item is not None:
            image_rect = self._pixmap_item.sceneBoundingRect()

        path = QPainterPath()
        first = True
        previous_point: Optional[QPointF] = None
        for i in range(overlay.n_samples + 1):
            fraction = i / overlay.n_samples
            if overlay.reverse_sampling:
                fraction = 1.0 - fraction
            if overlay.log_x_sampling:
                gx = math.exp(log_min + fraction * log_range)
            else:
                gx = overlay.x_min + fraction * x_range
            try:
                gy = overlay.evaluate(gx)
                sx, sy = self._graph_to_screen(gx, gy)
                sx = float(sx)
                sy = float(sy)
                if not (math.isfinite(float(gy))
                        and math.isfinite(sx) and math.isfinite(sy)):
                    first = True
                    previous_point = None
                    if overlay.stop_after_exit:
                        break
                    continue
                point = QPointF(sx, sy)
                if image_rect is not None:
                    if previous_point is None:
                        if image_rect.contains(point):
                            path.moveTo(point)
                            first = False
                        else:
                            first = True
                            if overlay.stop_after_exit:
                                break
                        previous_point = point
                        continue
                    clipped = self._clip_segment_to_rect(
                        previous_point, point, image_rect
                    )
                    previous_point = point
                    if clipped is None:
                        first = True
                        if overlay.stop_after_exit:
                            break
                        continue
                    clipped_start, clipped_end = clipped
                    current = path.currentPosition()
                    if (first or math.hypot(
                            current.x() - clipped_start.x(),
                            current.y() - clipped_start.y()) > 1e-7):
                        path.moveTo(clipped_start)
                    if math.hypot(
                            clipped_end.x() - clipped_start.x(),
                            clipped_end.y() - clipped_start.y()) > 1e-12:
                        path.lineTo(clipped_end)
                    first = not image_rect.contains(point)
                    if first and overlay.stop_after_exit:
                        break
                    continue
                if first:
                    path.moveTo(point)
                    first = False
                else:
                    path.lineTo(point)
                previous_point = point
            except Exception:
                first = True  # Luecke bei Fehler
                previous_point = None
                if overlay.stop_after_exit:
                    break

        painter.drawPath(path)
        painter.restore()

    @staticmethod
    def _clip_segment_to_rect(start: QPointF, end: QPointF,
                              rect: QRectF) -> Optional[tuple[QPointF, QPointF]]:
        """Schneidet ein Liniensegment mit Liang-Barsky exakt am Bildrand."""
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        t_min = 0.0
        t_max = 1.0
        boundaries = (
            (-dx, start.x() - rect.left()),
            (dx, rect.right() - start.x()),
            (-dy, start.y() - rect.top()),
            (dy, rect.bottom() - start.y()),
        )
        for direction, distance in boundaries:
            if abs(direction) <= 1e-15:
                if distance < 0.0:
                    return None
                continue
            ratio = distance / direction
            if direction < 0.0:
                t_min = max(t_min, ratio)
            else:
                t_max = min(t_max, ratio)
            if t_min > t_max:
                return None
        clipped_start = QPointF(
            start.x() + t_min * dx,
            start.y() + t_min * dy,
        )
        clipped_end = QPointF(
            start.x() + t_max * dx,
            start.y() + t_max * dy,
        )
        return clipped_start, clipped_end

    def _draw_fit_legend(self, painter: QPainter, rect: QRectF) -> None:
        """Zeichnet eine Legende fuer die Fit-Kurven in die rechte obere Ecke."""
        legend_overlays = [
            overlay for overlay in self._fit_overlays
            if overlay.show_in_legend
        ]
        if not legend_overlays:
            return

        painter.save()

        font = QFont("Sans", 8)
        painter.setFont(font)

        # Position: rechte obere Ecke der sichtbaren Szene
        margin = 10
        line_height = 16
        legend_width = 180
        legend_height = margin + len(legend_overlays) * line_height + margin

        lx = rect.right() - legend_width - margin
        ly = rect.top() + margin

        # Hintergrund
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(255, 255, 255, 200)))
        painter.drawRoundedRect(QRectF(lx, ly, legend_width, legend_height), 4, 4)

        for i, overlay in enumerate(legend_overlays):
            y_pos = ly + margin + i * line_height

            # Farb-Linie (Subpixel-Praezision)
            painter.setPen(QPen(overlay.color, 2, overlay.pen_style))
            painter.drawLine(QPointF(lx + 5, y_pos + 6),
                             QPointF(lx + 25, y_pos + 6))

            # Name
            painter.setPen(QPen(Qt.GlobalColor.black))
            painter.drawText(QPointF(lx + 30, y_pos + 10), overlay.name)

        painter.restore()

    # ── Hilfsfunktionen ────────────────────────────────────────────────

    def _find_nearest_marker(self, sx: float, sy: float,
                              radius: float) -> Optional[PointMarker]:
        best      = None
        best_dist = radius * radius
        for m in self._markers:
            d = (m.x - sx) ** 2 + (m.y - sy) ** 2
            if d < best_dist:
                best_dist = d
                best = m
        return best
