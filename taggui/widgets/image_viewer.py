from pathlib import Path

from PySide6.QtCore import (QEvent, QModelIndex, QPointF, QSize, QSizeF, Qt,
                            Signal, Slot)
from PySide6.QtGui import QImageReader, QPixmap, QResizeEvent
from PySide6.QtWidgets import (QFrame, QLabel, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from models.proxy_image_list_model import ProxyImageListModel
from utils.image import Image
from widgets.image_info_overlay import (ImageInfo, ImageInfoGroup,
                                        ImageInfoOverlay)

MAX_ZOOM_FACTOR = 4.0
ZOOM_STEP = 1.25
SCROLL_STEP = 60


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
        scaled_size = QSize(
            max(1, round(self.pixmap_orig.width() * self.zoom_factor)),
            max(1, round(self.pixmap_orig.height() * self.zoom_factor)))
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

    def zoom_by(self, scale: float):
        """Zoom by a scale factor, e.g. from a pinch gesture."""
        if not self.has_image() or scale <= 0:
            return
        self.is_zoom_to_fit = False
        zoom_fit_ratio = self.zoom_fit_ratio()
        min_factor = min(zoom_fit_ratio, 1.0)
        max_factor = max(MAX_ZOOM_FACTOR, zoom_fit_ratio)
        self.zoom_factor = min(max(self.zoom_factor * scale, min_factor),
                               max_factor)
        if self.zoom_factor == zoom_fit_ratio:
            self.is_zoom_to_fit = True
        self.update_image()

    def zoom_fit_ratio(self) -> float:
        widget_width = self.scroll_area.viewport().width()
        widget_height = self.scroll_area.viewport().height()
        if not self.has_image():
            return 1.0
        logical_size = self.pixmap_orig.deviceIndependentSize()
        image_width = logical_size.width()
        image_height = logical_size.height()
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
        # Install the event filter on the viewport and the scroll area as
        # well, because the wheel events may not reach the image label.
        self.scroll_area.viewport().installEventFilter(self)
        self.scroll_area.installEventFilter(self)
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
        if watched not in (self.image_label, self.scroll_area.viewport(),
                           self.scroll_area):
            return super().eventFilter(watched, event)
        event_type = event.type()
        if watched is self.image_label and event_type == QEvent.Type.Resize:
            self.position_overlay()
        elif event_type == QEvent.Type.MouseButtonDblClick:
            if event.button() == Qt.MouseButton.LeftButton:
                self.reset_view()
                return True
        elif event_type == QEvent.Type.MouseButtonPress:
            if (watched is self.image_label
                    and self.handle_overlay_click(
                        event.position().toPoint())):
                return True
            position = self.viewport_position(watched, event.position())
            if self.handle_mouse_press(position, event.button()):
                return True
        elif event_type == QEvent.Type.MouseMove:
            if self.drag_start_pos is not None:
                position = self.viewport_position(watched, event.position())
                self.handle_mouse_move(position)
                return True
        elif event_type == QEvent.Type.MouseButtonRelease:
            if self.handle_mouse_release(event.button()):
                return True
        elif event_type == QEvent.Type.Wheel:
            if event.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                    | Qt.KeyboardModifier.MetaModifier):
                position = self.viewport_position(watched, event.position())
                if event.angleDelta().y() > 0:
                    self.zoom_in(position)
                elif event.angleDelta().y() < 0:
                    self.zoom_out(position)
                return True
            return self.scroll_by_wheel(event)
        elif event_type == QEvent.Type.NativeGesture:
            if (event.gestureType()
                    == Qt.NativeGestureType.ZoomNativeGesture):
                position = self.viewport_position(watched, event.position())
                self.zoom_by(1.0 + event.value(), position)
                return True
        return super().eventFilter(watched, event)

    def viewport_position(self, watched, position: QPointF) -> QPointF:
        """The position of a mouse or wheel event in the viewport."""
        point = position.toPoint()
        if watched is self.image_label:
            point = self.image_label.mapTo(self.scroll_area.viewport(),
                                           point)
        elif watched is self.scroll_area:
            point = self.scroll_area.viewport().mapFrom(
                self.scroll_area, point)
        return QPointF(point)

    def handle_mouse_press(self, position: QPointF,
                           button: Qt.MouseButton) -> bool:
        if button == Qt.MouseButton.MiddleButton:
            # Reset zoom and toggle between the original size and fit mode.
            if self.image_label.is_zoom_to_fit:
                self.zoom_original()
            else:
                self.zoom_fit()
            return True
        if button == Qt.MouseButton.LeftButton:
            self.drag_start_pos = position
            self.drag_image_pos = (
                self.scroll_area.horizontalScrollBar().value(),
                self.scroll_area.verticalScrollBar().value())
            self.set_drag_cursor(True)
            return True
        return False

    def handle_mouse_move(self, position: QPointF) -> bool:
        if self.drag_start_pos is None:
            return False
        delta = position - self.drag_start_pos
        self.scroll_area.horizontalScrollBar().setValue(round(
            self.drag_image_pos[0] - delta.x()))
        self.scroll_area.verticalScrollBar().setValue(round(
            self.drag_image_pos[1] - delta.y()))
        return True

    def handle_mouse_release(self, button: Qt.MouseButton) -> bool:
        if (button == Qt.MouseButton.LeftButton
                and self.drag_start_pos is not None):
            self.drag_start_pos = None
            self.drag_image_pos = None
            self.set_drag_cursor(False)
            return True
        return False

    def set_drag_cursor(self, is_dragging: bool):
        cursor = (Qt.CursorShape.ClosedHandCursor if is_dragging
                  else Qt.CursorShape.ArrowCursor)
        self.image_label.setCursor(cursor)
        self.scroll_area.viewport().setCursor(cursor)

    def scroll_by_wheel(self, event) -> bool:
        """Pans the zoomed image with the wheel or the trackpad."""
        pixel_delta = event.pixelDelta()
        if not pixel_delta.isNull():
            delta_x = float(pixel_delta.x())
            delta_y = float(pixel_delta.y())
        else:
            angle_delta = event.angleDelta()
            delta_x = angle_delta.x() / 120 * SCROLL_STEP
            delta_y = angle_delta.y() / 120 * SCROLL_STEP
        if delta_x == 0 and delta_y == 0:
            return False
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            delta_x, delta_y = delta_y, delta_x
        horizontal_bar = self.scroll_area.horizontalScrollBar()
        vertical_bar = self.scroll_area.verticalScrollBar()
        if horizontal_bar.maximum() > 0:
            horizontal_bar.setValue(round(horizontal_bar.value() - delta_x))
        if vertical_bar.maximum() > 0:
            vertical_bar.setValue(round(vertical_bar.value() - delta_y))
        return True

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

    @Slot()
    def reset_view(self):
        """Reset the zoom to fit and scroll the image to the start."""
        if not self.has_image():
            return
        self.zoom_fit()
        self.scroll_area.horizontalScrollBar().setValue(0)
        self.scroll_area.verticalScrollBar().setValue(0)

    def _pan(self, horizontal_steps: int, vertical_steps: int):
        """Scroll the zoomed image by a fifth of the viewport.

        Has no effect when the image fits, because the scroll bars have no
        range to move through.
        """
        viewport_size = self.scroll_area.viewport().size()
        horizontal_step = max(1, viewport_size.width() // 5)
        vertical_step = max(1, viewport_size.height() // 5)
        horizontal_bar = self.scroll_area.horizontalScrollBar()
        vertical_bar = self.scroll_area.verticalScrollBar()
        horizontal_bar.setValue(
            horizontal_bar.value() + horizontal_steps * horizontal_step)
        vertical_bar.setValue(
            vertical_bar.value() + vertical_steps * vertical_step)

    @Slot()
    def pan_left(self):
        self._pan(-1, 0)

    @Slot()
    def pan_right(self):
        self._pan(1, 0)

    @Slot()
    def pan_up(self):
        self._pan(0, -1)

    @Slot()
    def pan_down(self):
        self._pan(0, 1)

    def zoom_by(self, scale: float, center_pos: QPointF | None = None):
        if not self.has_image():
            return
        factors = self.get_scroll_area_factors(center_pos)
        self.image_label.zoom_by(scale)
        self.move_scroll_area(factors)
        self.zoom_emit()

    def zoom_emit(self):
        if self.image_label.is_zoom_to_fit:
            self.zoom.emit(-1)
        else:
            self.zoom.emit(self.image_label.zoom_factor)

    def zoomed_image_size(self) -> QSizeF:
        """The logical size of the image at the current zoom."""
        logical_size = self.image_label.pixmap_orig.deviceIndependentSize()
        zoom_factor = self.image_label.zoom_factor
        return QSizeF(logical_size.width() * zoom_factor,
                      logical_size.height() * zoom_factor)

    def get_scroll_area_factors(
            self, position: QPointF | None = None
    ) -> tuple[float, float, float, float]:
        """
        Get the factors (fractions, percentages) of the mouse position on the
        image as well as it on the scroll area.
        """
        widget_pos = self.image_label.geometry()
        image_size = self.zoomed_image_size()
        viewport_width = max(1, self.scroll_area.viewport().width())
        viewport_height = max(1, self.scroll_area.viewport().height())
        if image_size.width() <= 0 or image_size.height() <= 0:
            return (0.5, 0.5, 0.5, 0.5)
        offset_x = ((viewport_width - image_size.width()) / 2
                    if image_size.width() < viewport_width else 0)
        offset_y = ((viewport_height - image_size.height()) / 2
                    if image_size.height() < viewport_height else 0)

        if position is not None:
            img_fac_x = ((position.x() - widget_pos.x() - offset_x)
                         / image_size.width())
            img_fac_y = ((position.y() - widget_pos.y() - offset_y)
                         / image_size.height())
            scroll_area_fac_x = position.x() / viewport_width
            scroll_area_fac_y = position.y() / viewport_height
        else:
            # No position, assume the center.
            img_fac_x = ((viewport_width / 2
                          - widget_pos.x() - offset_x) / image_size.width())
            img_fac_y = ((viewport_height / 2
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
        image_size = self.zoomed_image_size()
        viewport_width = max(1, self.scroll_area.viewport().width())
        viewport_height = max(1, self.scroll_area.viewport().height())
        if image_size.width() > viewport_width:
            scroll_area_x = img_fac_x * image_size.width()
            self.scroll_area.horizontalScrollBar().setValue(round(
                scroll_area_x - scroll_area_fac_x * viewport_width))
        if image_size.height() > viewport_height:
            scroll_area_y = img_fac_y * image_size.height()
            self.scroll_area.verticalScrollBar().setValue(round(
                scroll_area_y - scroll_area_fac_y * viewport_height))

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
