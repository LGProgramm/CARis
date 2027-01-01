"""Fortlaufende PDF-Ansicht mit begrenztem Bildspeicher und lokalen PDF-Koordinaten."""

from bisect import bisect_left, bisect_right

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QGraphicsScene, QGraphicsView

from schwaerzen import pdf

from .text_selection import PageText


def page_pixmap(page, scale):
    pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False)
    return QPixmap.fromImage(
        QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
    )


class Sheet(QGraphicsView):
    selected = Signal(int)
    text_selected = Signal(str)
    drawn = Signal(object)
    scaled = Signal(int)
    failed = Signal(str)
    page_changed = Signal(int)
    coverage_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.page = self.document = None
        self.mode = "pointer"
        self.fit = True
        self.fit_whole = False
        self.factor = 1
        self.active = self.current = -1
        self.drag = None
        self._text_page = None
        self._press = None
        self._selecting = False
        self._selection = ""
        self._selection_rects = []
        self.frames = []
        self.hits = []
        self.items = None
        self.rendered = {}
        self.rects = []
        self.coverage = {}
        self.covered = set()
        self.timer = QTimer(self, singleShot=True, interval=12)
        self.timer.timeout.connect(self.refresh)
        self.verticalScrollBar().valueChanged.connect(self.schedule)
        self.horizontalScrollBar().valueChanged.connect(self.schedule)

    def schedule(self, *_):
        if self.document is not None and not self.timer.isActive():
            self.timer.start()

    def reset(self):
        self.clear_text_selection()
        self._text_page = None
        self.document = self.page = None
        self.current = self.active = -1
        self.items = None
        self.hits = []
        self.drag = None
        self.frames = []
        self.rects = []
        self.rendered.clear()
        self.coverage.clear()
        self.covered.clear()
        self.scene().clear()
        self.timer.stop()

    def page_rect(self, i):
        return QRectF(self.rects[i])

    def attach(self, document, items):
        self.reset()
        sizes = [(pg.rect.width, pg.rect.height) for pg in document]
        self.max_w = max(w for w, h in sizes)
        self.max_h = max(h for w, h in sizes)
        y = 0
        for width, height in sizes:
            self.rects.append(QRectF((self.max_w - width) / 2, y, width, height))
            y += height + 36
        self.tops = [r.top() for r in self.rects]
        self.bottoms = [r.bottom() for r in self.rects]
        self.scene().setSceneRect(-20, -18, self.max_w + 40, y)
        self.document = document
        self.items = items
        self.set_scale(None if self.fit else self.factor)

    def load(self, document, index, items=None):
        if self.document is not document or self.items is not items:
            self.attach(document, items)
        self.cancel_drag()
        self.active = -1
        self.activate(index, notify=False)
        self.align_page(index)
        self.timer.stop()
        self.sync(follow=False, force=True)

    def align_page(self, index):
        rect = self.rects[index]
        # Align the first line at the top. Centre short pages at small zoom levels.
        half = self.viewport().height() / (2 * self.factor)
        y = rect.top() - 18 + min(half, (rect.height() + 36) / 2)
        self.centerOn(rect.center().x(), y)

    def activate(self, i, notify=True):
        if self.current == i:
            return
        self.cancel_drag()
        self.clear_text_selection()
        self._text_page = None
        self.current = i
        self.page = self.document[i]
        self.hits = self.items[i][0] if self.items is not None else []
        self.active = -1
        if notify:
            self.page_changed.emit(i)

    def set_scale(self, scale):
        if self.document is None:
            return
        self.cancel_drag()
        self.fit = scale is None
        self.factor = (
            max(40, self.width() - 16) / (self.max_w + 40) if self.fit else max(0.15, min(5, scale))
        )
        if self.fit and self.fit_whole:
            self.factor = min(self.factor, max(40, self.height() - 6) / (self.max_h + 36))
        transform = self.transform()
        transform.reset()
        transform.scale(self.factor, self.factor)
        self.setTransform(transform)
        self.scaled.emit(round(self.factor * 100))
        self.schedule()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.document is not None:
            if self.fit:
                self.set_scale(None)
            self.schedule()

    def showEvent(self, event):
        super().showEvent(event)
        self.schedule()

    def hideEvent(self, event):
        self.timer.stop()
        self.cancel_drag()
        super().hideEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self.set_scale(self.factor * (1.15 if event.angleDelta().y() > 0 else 1 / 1.15))
            event.accept()
        else:
            super().wheelEvent(event)

    def refresh(self):
        if self.document is None or not self.isVisible():
            return
        try:
            self.sync()
        except Exception as exc:
            self.failed.emit(str(exc))

    def sync(self, follow=True, force=False):
        area = self.mapToScene(self.viewport().rect()).boundingRect()
        first = min(len(self.rects) - 1, bisect_left(self.bottoms, area.top()))
        last = max(first, bisect_right(self.tops, area.bottom()) - 1)
        if self.drag is None and self._press is None and follow:
            idx = bisect_right(self.tops, area.center().y() + 18) - 1
            bar = self.verticalScrollBar()
            if bar.value() == bar.minimum():
                idx = 0
            elif bar.value() == bar.maximum():
                idx = len(self.rects) - 1
            idx = min(last, max(first, idx))
        else:
            idx = self.current
        # Keep a single neighbour on each side so short reverse scrolls are cheap.
        for n in list(self.rendered):
            if n < first - 1 or n > last + 1:
                image, shadow, _, shapes = self.rendered.pop(n)
                for obj in [image, shadow] + [shape for _, shape in shapes]:
                    self.scene().removeItem(obj)
        changed = force or idx != self.current
        for n in range(first, last + 1):
            rect = self.rects[n]
            ratio = min(
                max(0.33, self.factor * self.devicePixelRatioF() * 1.25),
                3600 / max(rect.width(), rect.height()),
            )
            old = self.rendered.get(n)
            if old and abs(old[2] - ratio) < 0.001 and not (force and n == idx):
                continue
            pix = page_pixmap(self.document[n], ratio)
            if pix.isNull():
                raise RuntimeError(f"Seite {n + 1} enthält kein darstellbares Bild.")
            if old:
                image, shadow, _, shapes = old
                image.setPixmap(pix)
            else:
                shadow = self.scene().addRect(
                    rect.translated(1, 2), QPen(Qt.NoPen), QColor(0, 0, 0, 32)
                )
                shadow.setZValue(-2)
                image = self.scene().addPixmap(pix)
                image.setPos(rect.topLeft())
                image.setZValue(-1)
                shapes = []
            image.setScale(1 / ratio)
            image.setTransformationMode(Qt.SmoothTransformation)
            self.rendered[n] = (image, shadow, ratio, shapes)
            changed = True
        if idx != self.current:
            self.activate(idx)
            if self.document is None:
                return
        if changed:
            self.overlay()
        self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        # Only count actual displayed areas of the review, never the export proof.
        if self.items is None or self.document is None or not self.isVisible():
            return
        area = self.mapToScene(self.viewport().rect()).boundingRect()
        dirty = False
        for n in self.rendered:
            if n in self.covered:
                continue
            rect = self.rects[n]
            if area.left() > rect.left() + 0.5 or area.right() < rect.right() - 0.5:
                continue
            visible = rect.intersected(area)
            if visible.isEmpty():
                continue
            intervals = self.coverage.setdefault(n, [])
            intervals.append((visible.top(), visible.bottom()))
            merged = []
            for a, b in sorted(intervals):
                if merged and a <= merged[-1][1] + 0.5:
                    merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
                else:
                    merged.append((a, b))
            self.coverage[n] = merged
            if (
                len(merged) == 1
                and merged[0][0] <= rect.top() + 0.5
                and merged[0][1] >= rect.bottom() - 0.5
            ):
                self.covered.add(n)
                dirty = True
        if dirty:
            self.coverage_changed.emit()

    def invalidate(self, n):
        self.covered.discard(n)
        self.coverage.pop(n, None)

    def set_mode(self, mode):
        self.cancel_drag()
        self.clear_text_selection()
        self.mode = mode
        self.viewport().setCursor(Qt.CrossCursor if mode == "draw" else Qt.ArrowCursor)
        self.overlay()

    def overlay(self):
        self.frames = []
        if self.items is None:
            return
        for n, (_, _, _, shapes) in self.rendered.items():
            for _, shape in shapes:
                self.scene().removeItem(shape)
            shapes.clear()
            origin = self.rects[n].topLeft()
            rotation = self.document[n].rotation_matrix
            for i, (_, areas, on) in enumerate(self.items[n][0]):
                if self.mode == "eye" and not on:
                    continue
                for b in areas:
                    r = (b + (-2, -2, 2, 2)) * rotation
                    rect = (
                        QRectF(r.x0, r.y0, r.width, r.height)
                        .translated(origin)
                        .intersected(self.rects[n])
                    )
                    if self.mode == "eye":
                        pen, fill = QPen(Qt.NoPen), QBrush(Qt.black)
                    else:
                        selected = n == self.current and i == self.active
                        color = QColor("#bf2441" if on else "#146ac6")
                        pen = QPen(
                            color, 2.6 if selected else 1.2, Qt.SolidLine if on else Qt.DashLine
                        )
                        pen.setCosmetic(True)
                        color.setAlpha(86 if selected else 42)
                        fill = QBrush(color)
                    shape = self.scene().addRect(rect, pen, fill)
                    shapes.append((i, shape))
            if n == self.current:
                self.frames = shapes

    def highlight(self, index, scroll=True):
        self.active = index
        self.overlay()
        if scroll:
            for i, shape in self.frames:
                if i == index:
                    self.ensureVisible(shape, 40, 90)
                    break

    def cancel_drag(self):
        if self._press is not None:
            self.clear_text_selection()
        if self.drag is not None:
            self.scene().removeItem(self.drag)
            self.drag = None

    def selected_text(self):
        return self._selection

    def selection_contains(self, scene_point):
        return any(rect.contains(scene_point) for rect in self._selection_rects)

    def clear_text_selection(self):
        self._press = None
        self._selecting = False
        if self._selection:
            self._selection = ""
            self._selection_rects.clear()
            self.viewport().update()
            self.text_selected.emit("")

    def copy_selection(self):
        if not self._selection or self.mode != "pointer" or self.items is None:
            return False
        QApplication.clipboard().setText(self._selection)
        return True

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy) and self.copy_selection():
            event.accept()
            return
        super().keyPressEvent(event)

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        for area in self._selection_rects:
            painter.fillRect(area, QColor(40, 130, 255, 100))

    def _page_text(self):
        if self._text_page is None:
            self._text_page = PageText(self.page)
        return self._text_page

    def _pdf_point(self, pt):
        local = pt - self.rects[self.current].topLeft()
        return pdf.Point(local.x(), local.y()) * self.page.derotation_matrix

    def _extend_selection(self, pt):
        if not self._selecting:
            if (pt - self._press).manhattanLength() * self.factor < 3:
                return
            self._selecting = True
            self.selected.emit(-1)
            self._anchor = self._page_text().endpoint(self._pdf_point(self._press), start=True)
            self.viewport().setCursor(Qt.IBeamCursor)
        text, boxes = self._page_text().select(self._anchor, self._pdf_point(pt))
        page = self.rects[self.current]
        self._selection = text
        self._selection_rects = []
        for box in boxes:
            r = box * self.page.rotation_matrix
            area = QRectF(r.x0, r.y0, r.width, r.height).translated(page.topLeft())
            self._selection_rects.append(area.intersected(page))
        self.viewport().update()

    def activate_at(self, position):
        """Auch am Seitenübergang gehört der Klick zur Seite unter dem Mauszeiger."""
        if self.page is None:
            return None
        pt = self.mapToScene(position)
        n = bisect_right(self.tops, pt.y()) - 1
        if n not in self.rendered or not self.rects[n].contains(pt):
            return None
        if n != self.current:
            self.activate(n)
            if self.document is None:
                return None
            self.overlay()
        return pt

    def hit_at(self, pt):
        return next((i for i, shape in reversed(self.frames) if shape.rect().contains(pt)), -1)

    def mousePressEvent(self, event):
        if self.page is None or event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        self.clear_text_selection()
        pt = self.activate_at(event.position().toPoint())
        if pt is None:
            return
        if self.mode == "draw":
            self.origin = pt
            self.drag = self.scene().addRect(
                QRectF(pt, pt), QPen(QColor("#bf2441"), 1), QColor(191, 36, 65, 58)
            )
        elif self.mode == "pointer" and self.items is not None:
            # Erst beim Loslassen ist klar, ob ein Klick oder eine Textauswahl gemeint war.
            self.setFocus(Qt.MouseFocusReason)
            self._press = pt

    def mouseMoveEvent(self, event):
        pt = self.mapToScene(event.position().toPoint())
        if self.drag is not None:
            self.drag.setRect(
                QRectF(self.origin, pt).normalized().intersected(self.rects[self.current])
            )
        elif self._press is not None:
            self._extend_selection(pt)
        elif self.mode == "pointer" and self.page is not None:
            over = any(
                s.rect().contains(pt)
                for _, _, _, shapes in self.rendered.values()
                for _, s in shapes
            )
            cursor = Qt.PointingHandCursor if over else Qt.ArrowCursor
            if not over and self.items is not None and self.rects[self.current].contains(pt):
                if self._page_text().contains(self._pdf_point(pt)):
                    cursor = Qt.IBeamCursor
            self.viewport().setCursor(cursor)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._press is not None:
            self._extend_selection(self.mapToScene(event.position().toPoint()))
            start, selecting = self._press, self._selecting
            self._press = None
            self._selecting = False
            if selecting:
                self.text_selected.emit(self._selection)
            else:
                self.selected.emit(self.hit_at(start))
            return
        if self.drag is None:
            return super().mouseReleaseEvent(event)
        rect = self.drag.rect().translated(-self.rects[self.current].topLeft())
        self.cancel_drag()
        if rect.width() * self.factor >= 4 and rect.height() * self.factor >= 4:
            b = (
                pdf.Rect(rect.left(), rect.top(), rect.right(), rect.bottom())
                * self.page.derotation_matrix
            )
            self.drawn.emit(b & (self.page.rect * self.page.derotation_matrix))
