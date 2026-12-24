from pathlib import Path

from PySide6.QtCore import (QEvent, QModelIndex, QPointF, Qt, Signal, Slot)
from PySide6.QtGui import QImageReader, QPixmap, QResizeEvent
from PySide6.QtWidgets import (QFrame, QLabel, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from models.proxy_image_list_model import ProxyImageListModel
from utils.image import Image
from widgets.image_info_overlay import (ImageInfo, ImageInfoGroup,
                                        ImageInfoOverlay)

MAX_ZOOM_FACTOR = 4.0
ZOOM_STEP = 1.25


class ImageLabel(QLabel):
    def __init__(self, scroll_area: QScrollArea):
        super().__init__()
        self.scroll_area = scroll_area
        self.image_path = None
        self.pixmap_orig = None
        self.is_zoom_to_fit = True
        self.zoom_factor = 1.0
        self.in_update = False
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)
        self.setScaledContents(False)

    def has_image(self) -> bool:
        return self.pixmap_orig is not None and not self.pixmap_orig.isNull()

    def resizeEvent(self, event: QResizeEvent):
        """Resize the image whenever the label is resized."""
        if self.image_path:
            self.update_image()
        super().resizeEvent(event)

    def load_image(self, image_path: Path):
        self.image_path = image_path
        image_reader = QImageReader(str(image_path))
        # Rotate the image according to the orientation tag.
        image_reader.setAutoTransform(True)
        self.pixmap_orig = QPixmap.fromImageReader(image_reader)
        self.pixmap_orig.setDevicePixelRatio(self.devicePixelRatio())
        self.update_image()

    def update_image(self):
        if not self.has_image() or self.in_update:
            return
        self.in_update = True
        if self.is_zoom_to_fit:
            self.zoom_factor = self.zoom_fit_ratio()
        scaled_size = (self.pixmap_orig.size()
                       * self.pixmap_orig.devicePixelRatio()
                       * self.zoom_factor)
        pixmap = self.pixmap_orig.scaled(
            scaled_size, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        self.setPixmap(pixmap)
        self.adjustSize()
        self.in_update = False

    def zoom_in(self):
        self.is_zoom_to_fit = False
        max_factor = max(MAX_ZOOM_FACTOR, self.zoom_fit_ratio())
        self.zoom_factor = min(self.zoom_factor * ZOOM_STEP, max_factor)
        self.update_image()

    def zoom_out(self):
        self.is_zoom_to_fit = False
        zoom_fit_ratio = self.zoom_fit_ratio()
        self.zoom_factor = max(self.zoom_factor / ZOOM_STEP,
                               min(zoom_fit_ratio, 1.0))
        if self.zoom_factor == zoom_fit_ratio:
            # At the limit, activate the fit mode again.
            self.is_zoom_to_fit = True
        self.update_image()

    def zoom_original(self):
        self.is_zoom_to_fit = False
        self.zoom_factor = 1.0
        self.update_image()

    def zoom_fit(self):
        self.is_zoom_to_fit = True
        self.update_image()

    def zoom_fit_ratio(self) -> float:
        widget_width = self.scroll_area.viewport().width()
        widget_height = self.scroll_area.viewport().height()
        if not self.has_image():
            return 1.0
        image_width = self.pixmap_orig.width()
        image_height = self.pixmap_orig.height()
        if image_width > 0 and image_height > 0:
            width_ratio = widget_width / image_width
            height_ratio = widget_height / image_height
            return min(width_ratio, height_ratio)
        return 1.0


class ImageViewer(QWidget):
    """The large image, with an overlay showing its details."""
    zoom = Signal(float, name='zoomChanged')

    def __init__(self, proxy_image_list_model: ProxyImageListModel):
        super().__init__()
        self.proxy_image_list_model = proxy_image_list_model
        self.drag_start_pos = None
        self.drag_image_pos = None
        self.scroll_area = QScrollArea()
        self.scroll_area.setFrameStyle(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # Install the event filter on the viewport as well, because the wheel
        # events may not reach the image label.
        self.scroll_area.viewport().installEventFilter(self)
        self.image_label = ImageLabel(self.scroll_area)
        self.scroll_area.setWidget(self.image_label)
        self.overlay = ImageInfoOverlay(self.image_label)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.scroll_area)
        self.image_label.installEventFilter(self)

    def eventFilter(self, watched, event):
        """Keeps the overlay in the top left corner of the image, handles the
        clicks on it, and handles zooming and panning."""
        if watched in (self.image_label, self.scroll_area.viewport()):
            if watched is self.image_label:
                if event.type() == QEvent.Type.Resize:
                    self.position_overlay()
                elif event.type() == QEvent.Type.MouseButtonPress:
                    if not self.handle_overlay_click(event.pos()):
                        self.handle_mouse_press(event)
                elif event.type() == QEvent.Type.MouseMove:
                    self.handle_mouse_move(event)
                elif event.type() == QEvent.Type.MouseButtonRelease:
                    self.handle_mouse_release(event)
            if event.type() == QEvent.Type.Wheel:
                if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    position = event.position()
                    if watched is self.image_label:
                        position = QPointF(
                            self.scroll_area.viewport().mapFrom(
                                self.image_label, position.toPoint()))
                    if event.angleDelta().y() > 0:
                        self.zoom_in(position)
                    else:
                        self.zoom_out(position)
                    return True
        return super().eventFilter(watched, event)

    def handle_mouse_press(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            # Reset zoom and toggle between the original size and fit mode.
            if self.image_label.is_zoom_to_fit:
                self.zoom_original()
            else:
                self.zoom_fit()
        elif event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_pos = event.pos()
            self.drag_image_pos = (
                self.scroll_area.horizontalScrollBar().value(),
                self.scroll_area.verticalScrollBar().value())
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def handle_mouse_move(self, event):
        if self.drag_start_pos is None:
            return
        delta = event.pos() - self.drag_start_pos
        self.scroll_area.horizontalScrollBar().setValue(
            self.drag_image_pos[0] - delta.x())
        self.scroll_area.verticalScrollBar().setValue(
            self.drag_image_pos[1] - delta.y())

    def handle_mouse_release(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_pos = None
            self.drag_image_pos = None
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def has_image(self) -> bool:
        return self.image_label.has_image()

    @Slot()
    def zoom_in(self, center_pos: QPointF | None = None):
        if not self.has_image():
            return
        factors = self.get_scroll_area_factors(center_pos)
        self.image_label.zoom_in()
        self.move_scroll_area(factors)
        self.zoom_emit()

    @Slot()
    def zoom_out(self, center_pos: QPointF | None = None):
        if not self.has_image():
            return
        factors = self.get_scroll_area_factors(center_pos)
        self.image_label.zoom_out()
        self.move_scroll_area(factors)
        self.zoom_emit()

    @Slot()
    def zoom_original(self):
        if not self.has_image():
            return
        factors = self.get_scroll_area_factors()
        self.image_label.zoom_original()
        self.move_scroll_area(factors)
        self.zoom_emit()

    @Slot()
    def zoom_fit(self):
        if not self.has_image():
            return
        self.image_label.zoom_fit()
        self.zoom_emit()

    def zoom_emit(self):
        if self.image_label.is_zoom_to_fit:
            self.zoom.emit(-1)
        else:
            self.zoom.emit(self.image_label.zoom_factor)

    def get_scroll_area_factors(
            self, position: QPointF | None = None
    ) -> tuple[float, float, float, float]:
        """
        Get the factors (fractions, percentages) of the mouse position on the
        image as well as it on the scroll area.
        """
        widget_pos = self.image_label.geometry()
        image_size = (self.image_label.pixmap_orig.size()
                      * self.image_label.zoom_factor)
        viewport_width = self.scroll_area.viewport().width()
        viewport_height = self.scroll_area.viewport().height()
        if image_size.width() <= 0 or image_size.height() <= 0:
            return (0.5, 0.5, 0.5, 0.5)
        offset_x = ((viewport_width - image_size.width()) / 2
                    if image_size.width() < viewport_width else 0)
        offset_y = ((viewport_height - image_size.height()) / 2
                    if image_size.height() < viewport_height else 0)

        if position:
            img_fac_x = ((position.x() - widget_pos.x() - offset_x)
                         / image_size.width())
            img_fac_y = ((position.y() - widget_pos.y() - offset_y)
                         / image_size.height())
            scroll_area_fac_x = (position.x()
                                 / self.scroll_area.viewport().width())
            scroll_area_fac_y = (position.y()
                                 / self.scroll_area.viewport().height())
        else:
            # No position, assume the center.
            img_fac_x = ((self.scroll_area.viewport().width() / 2
                          - widget_pos.x() - offset_x) / image_size.width())
            img_fac_y = ((self.scroll_area.viewport().height() / 2
                          - widget_pos.y() - offset_y) / image_size.height())
            scroll_area_fac_x = 0.5
            scroll_area_fac_y = 0.5
        return (img_fac_x, img_fac_y, scroll_area_fac_x, scroll_area_fac_y)

    def move_scroll_area(self, factors):
        """
        Move the image in the scroll area so that the (fractional) position
        on the image appears on the (fractional) position of the scroll area.
        """
        img_fac_x, img_fac_y, scroll_area_fac_x, scroll_area_fac_y = factors
        image_size = (self.image_label.pixmap_orig.size()
                      * self.image_label.zoom_factor)
        if image_size.width() > self.scroll_area.viewport().width():
            viewport_x = (scroll_area_fac_x
                          * self.scroll_area.viewport().width())
            scroll_area_x = img_fac_x * image_size.width()
            self.scroll_area.horizontalScrollBar().setValue(
                int(scroll_area_x - viewport_x))
        if image_size.height() > self.scroll_area.viewport().height():
            viewport_y = (scroll_area_fac_y
                          * self.scroll_area.viewport().height())
            scroll_area_y = img_fac_y * image_size.height()
            self.scroll_area.verticalScrollBar().setValue(
                int(scroll_area_y - viewport_y))

    def handle_overlay_click(self, position) -> bool:
        """Clicks the line of the overlay that does something.

        The overlay is transparent for the mouse, so the click arrives
        here. Returns whether the click was on the overlay.
        """
        action = self.overlay.action_at(
            position.x() - self.overlay.x(),
            position.y() - self.overlay.y())
        if action is None:
            return False
        _action, entry_index = action
        self.overlay.toggle(entry_index)
        self.position_overlay()
        return True

    def position_overlay(self):
        """Places the overlay in the top left corner of the image."""
        # The overlay takes the width that is left of the image, so that
        # its text is folded instead of cut.
        self.overlay.set_max_width(self.image_label.width() - 24)
        self.overlay.resize(self.overlay.sizeHint())
        self.overlay.move(12, 12)

    @Slot()
    def load_image(self, proxy_image_index: QModelIndex):
        image: Image = self.proxy_image_list_model.data(
            proxy_image_index, Qt.ItemDataRole.UserRole)
        self.image_label.load_image(image.path)
        self.zoom_emit()
        self.position_overlay()

    def set_overlay_info(self, entries: list[ImageInfo],
                         hidden_count: int = 0):
        """Sets the information shown in the overlay."""
        self.overlay.set_info(ImageInfoGroup(entries=entries,
                                             hidden_count=hidden_count))
        self.position_overlay()

    def clear_overlay_info(self):
        self.overlay.clear()
        self.position_overlay()
