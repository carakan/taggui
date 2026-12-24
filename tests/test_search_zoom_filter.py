"""Tests for the debounced image filter, tag search and image zoom."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / 'taggui'))
sys.path.insert(0, str(Path(__file__).parent))

# The tests use settings of their own, to keep away from the ones
# of the user.
import settings_isolation  # noqa: E402,F401

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QImage, QMouseEvent,  # noqa: E402
                           QPainter, QPixmap, QWheelEvent)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402


class FeaturesTestCase(unittest.TestCase):
    """Common setup with three valid images and their tags."""

    tags = ['cat, red', 'dog, blue', 'cat, blue']

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.app = QApplication.instance() or QApplication([])
        self.original_information = QMessageBox.information
        self.original_critical = QMessageBox.critical
        QMessageBox.information = staticmethod(
            lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
        QMessageBox.critical = staticmethod(
            lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
        for index in range(3):
            image = QImage(2000, 1000, QImage.Format.Format_RGB32)
            image.fill(Qt.GlobalColor.red)
            image.save(str(self.root / f'i{index}.png'))
            (self.root / f'i{index}.txt').write_text(self.tags[index])
        from widgets.main_window import MainWindow
        self.main_window = MainWindow(self.app)
        self.main_window.load_directory(self.root)
        self.app.processEvents()
        self.proxy_model = self.main_window.proxy_image_list_model
        self.filter_line_edit = (self.main_window.image_list
                                 .filter_line_edit)

    def tearDown(self):
        QMessageBox.information = self.original_information
        QMessageBox.critical = self.original_critical
        self.main_window.close()
        self.app.processEvents()
        self.directory.cleanup()

    def show_main_window(self):
        self.main_window.resize(900, 700)
        self.main_window.show()
        QTest.qWait(100)
        self.app.processEvents()

    def wait_for_filter(self):
        QTest.qWait(250)
        self.app.processEvents()


class DebouncedFilterTest(FeaturesTestCase):
    """The image list filter is applied after a pause of typing."""

    def test_the_filter_is_not_applied_immediately(self):
        self.filter_line_edit.setText('tag:cat')
        self.assertEqual(self.proxy_model.rowCount(), 3)
        self.wait_for_filter()
        self.assertEqual(self.proxy_model.rowCount(), 2)

    def test_rapid_typing_applies_only_the_last_filter(self):
        self.filter_line_edit.setText('tag:c')
        self.filter_line_edit.setText('tag:dog')
        self.wait_for_filter()
        self.assertEqual(self.proxy_model.rowCount(), 1)

    def test_apply_image_list_filter_stops_the_timer(self):
        self.filter_line_edit.setText('tag:cat')
        self.main_window.apply_image_list_filter()
        self.assertEqual(self.proxy_model.rowCount(), 2)
        self.assertFalse(self.main_window.filter_timer.isActive())

    def test_filtering_by_a_selected_tag_is_immediate(self):
        self.main_window.set_image_list_filter_text('cat')
        self.assertEqual(self.proxy_model.rowCount(), 2)

    def test_clearing_the_filter_shows_all_images(self):
        self.main_window.set_image_list_filter_text('cat')
        self.main_window.clear_image_list_filter()
        self.assertEqual(self.proxy_model.rowCount(), 3)
        self.assertEqual(self.filter_line_edit.text(), '')
        self.assertIsNone(self.proxy_model.filter)


class SearchInTagsTest(FeaturesTestCase):
    """The search highlights the text and filters the images by tags."""

    def test_search_filters_the_tags_case_insensitively(self):
        self.main_window.apply_tag_search('CAT')
        self.assertEqual(self.filter_line_edit.text(), 'search:"CAT"')
        self.assertEqual(self.proxy_model.rowCount(), 2)

    def test_search_does_not_match_the_file_name(self):
        self.main_window.apply_tag_search('i0')
        self.assertEqual(self.proxy_model.rowCount(), 0)

    def test_search_highlights_all_tag_views(self):
        self.main_window.apply_tag_search('cat')
        self.assertEqual(self.main_window.tag_search_text, 'cat')
        self.assertEqual(
            self.main_window.image_list.list_view.delegate.highlight_text,
            'cat')
        self.assertEqual(
            self.main_window.image_tags_editor.image_tags_list
            .delegate.highlight_text, 'cat')
        self.assertEqual(
            self.main_window.all_tags_editor.all_tags_list
            .delegate.highlight_text, 'cat')

    def test_search_combines_with_the_existing_filter(self):
        self.filter_line_edit.setText('tag:blue')
        self.main_window.apply_image_list_filter()
        self.main_window.apply_tag_search('cat')
        self.assertEqual(self.filter_line_edit.text(),
                         'tag:blue AND search:"cat"')
        self.assertEqual(self.proxy_model.rowCount(), 1)

    def test_a_new_search_replaces_the_old_search_clause(self):
        self.main_window.apply_tag_search('cat')
        self.main_window.apply_tag_search('dog')
        self.assertEqual(self.filter_line_edit.text(), 'search:"dog"')
        self.assertEqual(self.proxy_model.rowCount(), 1)

    def test_an_empty_search_removes_the_search_clause(self):
        self.filter_line_edit.setText('tag:blue')
        self.main_window.apply_image_list_filter()
        self.main_window.apply_tag_search('cat')
        self.main_window.apply_tag_search('')
        self.assertEqual(self.filter_line_edit.text(), 'tag:blue')
        self.assertEqual(self.main_window.tag_search_text, '')
        self.assertFalse(
            self.main_window.all_tags_editor.all_tags_list
            .delegate.highlight_text)
        self.assertEqual(self.proxy_model.rowCount(), 2)

    def test_removing_search_clauses_keeps_the_other_clauses(self):
        from widgets.image_list import FilterLineEdit
        self.assertEqual(
            FilterLineEdit.remove_search_clauses(
                'tag:x AND search:"a b"'),
            'tag:x')
        self.assertEqual(
            FilterLineEdit.remove_search_clauses(
                'search:"a" OR tag:x'),
            'tag:x')
        self.assertEqual(
            FilterLineEdit.remove_search_clauses('search:"a"'), '')

    def test_the_search_dialog_applies_the_search(self):
        from PySide6.QtWidgets import QInputDialog
        original_get_text = QInputDialog.getText
        QInputDialog.getText = staticmethod(
            lambda *args, **kwargs: ('dog', True))
        try:
            self.main_window.show_tag_search_dialog()
        finally:
            QInputDialog.getText = original_get_text
        self.assertEqual(self.filter_line_edit.text(), 'search:"dog"')
        self.assertEqual(self.proxy_model.rowCount(), 1)

    def test_highlighted_views_paint(self):
        self.show_main_window()
        self.main_window.apply_tag_search('cat')
        self.main_window.image_list.list_view.grab()
        self.main_window.image_tags_editor.image_tags_list.grab()
        self.main_window.all_tags_editor.all_tags_list.grab()

    def test_matched_ranges_are_case_insensitive(self):
        from utils.text_highlight import iter_matched_ranges
        self.assertEqual(list(iter_matched_ranges('Cat and cat', 'cat')),
                         [(0, 3), (8, 11)])

    def test_drawing_highlighted_text_does_not_crash(self):
        from utils.text_highlight import draw_highlighted_text
        pixmap = QPixmap(200, 50)
        pixmap.fill(Qt.GlobalColor.white)
        painter = QPainter(pixmap)
        try:
            draw_highlighted_text(painter, pixmap.rect(), 'cat, red', 'cat',
                                  QFont('Arial', 12), QColor('black'), 2)
        finally:
            painter.end()


class ImageZoomTest(FeaturesTestCase):
    """Zooming and panning the large image."""

    def setUp(self):
        super().setUp()
        self.show_main_window()
        self.viewer = self.main_window.image_viewer
        self.label = self.viewer.image_label

    def test_the_image_is_loaded_at_fit_zoom(self):
        self.assertTrue(self.label.has_image())
        self.assertTrue(self.label.is_zoom_to_fit)
        self.assertGreater(self.label.zoom_factor, 0)
        self.assertTrue(
            self.main_window.zoom_fit_best_action.isChecked())

    def test_zoom_in_original_and_fit_actions(self):
        fit_factor = self.label.zoom_factor
        self.main_window.zoom_in_action.trigger()
        self.app.processEvents()
        self.assertFalse(self.label.is_zoom_to_fit)
        self.assertGreater(self.label.zoom_factor, fit_factor)
        self.assertFalse(
            self.main_window.zoom_fit_best_action.isChecked())
        self.assertFalse(self.main_window.zoom_original_action.isChecked())
        self.main_window.zoom_original_action.trigger()
        self.app.processEvents()
        self.assertEqual(self.label.zoom_factor, 1.0)
        self.assertTrue(self.main_window.zoom_original_action.isChecked())
        self.main_window.zoom_fit_best_action.trigger()
        self.app.processEvents()
        self.assertTrue(self.label.is_zoom_to_fit)
        self.assertTrue(
            self.main_window.zoom_fit_best_action.isChecked())

    def test_zoom_out_decreases_the_zoom(self):
        self.main_window.zoom_in_action.trigger()
        self.main_window.zoom_in_action.trigger()
        self.app.processEvents()
        zoomed_factor = self.label.zoom_factor
        self.main_window.zoom_out_action.trigger()
        self.app.processEvents()
        self.assertLess(self.label.zoom_factor, zoomed_factor)

    def test_zoom_emits_the_factor(self):
        factors = []
        self.viewer.zoom.connect(factors.append)
        self.viewer.zoom_original()
        self.viewer.zoom_fit()
        self.assertEqual(factors[-2:], [1.0, -1.0])

    def send_wheel(self, watched, modifiers, angle_delta=QPoint(0, 120)):
        position = QPointF(100, 100)
        event = QWheelEvent(
            position, position, QPoint(), angle_delta,
            Qt.MouseButton.NoButton, modifiers,
            Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(watched, event)
        self.app.processEvents()

    def test_ctrl_wheel_zooms_around_the_cursor(self):
        self.viewer.zoom_original()
        self.app.processEvents()
        before = self.label.zoom_factor
        self.send_wheel(
            self.viewer.scroll_area.viewport(),
            Qt.KeyboardModifier.ControlModifier)
        self.assertGreater(self.label.zoom_factor, before)

    def test_meta_wheel_zooms_too(self):
        # On macOS the Control key is reported as the Meta modifier.
        self.viewer.zoom_original()
        self.app.processEvents()
        before = self.label.zoom_factor
        self.send_wheel(
            self.viewer.image_label, Qt.KeyboardModifier.MetaModifier)
        self.assertGreater(self.label.zoom_factor, before)

    def test_plain_wheel_pans_instead_of_zooming(self):
        self.viewer.zoom_original()
        for _ in range(2):
            self.viewer.zoom_in()
        self.app.processEvents()
        vertical_bar = self.viewer.scroll_area.verticalScrollBar()
        vertical_bar.setValue(0)
        before = self.label.zoom_factor
        self.send_wheel(
            self.viewer.scroll_area.viewport(),
            Qt.KeyboardModifier.NoModifier, QPoint(0, -120))
        self.assertEqual(self.label.zoom_factor, before)
        self.assertGreater(vertical_bar.value(), 0)
        # The wheel also pans when it is delivered to the image label.
        value = vertical_bar.value()
        self.send_wheel(
            self.viewer.image_label,
            Qt.KeyboardModifier.NoModifier, QPoint(0, -120))
        self.assertGreater(vertical_bar.value(), value)

    def test_middle_click_toggles_the_fit_and_original_size(self):
        position = QPointF(100, 100)
        event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress, position, position,
            Qt.MouseButton.MiddleButton, Qt.MouseButton.MiddleButton,
            Qt.KeyboardModifier.NoModifier)
        self.viewer.eventFilter(self.label, event)
        self.assertFalse(self.label.is_zoom_to_fit)
        self.assertEqual(self.label.zoom_factor, 1.0)
        self.viewer.eventFilter(self.label, event)
        self.assertTrue(self.label.is_zoom_to_fit)

    def test_dragging_pans_the_zoomed_image(self):
        self.viewer.zoom_original()
        for _ in range(3):
            self.viewer.zoom_in()
        self.app.processEvents()
        horizontal_bar = self.viewer.scroll_area.horizontalScrollBar()
        vertical_bar = self.viewer.scroll_area.verticalScrollBar()
        self.assertGreater(horizontal_bar.maximum(), 0)
        self.assertGreater(vertical_bar.maximum(), 0)
        horizontal_bar.setValue(0)
        vertical_bar.setValue(0)

        def mouse_event(event_type, position, button, buttons):
            return QMouseEvent(
                event_type, QPointF(position), QPointF(position), button,
                buttons, Qt.KeyboardModifier.NoModifier)

        press_position = QPoint(400, 300)
        viewport_start = self.label.mapTo(
            self.viewer.scroll_area.viewport(), press_position)
        end_position = viewport_start - QPoint(100, 100)
        press = mouse_event(
            QMouseEvent.Type.MouseButtonPress, press_position,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        move = mouse_event(
            QMouseEvent.Type.MouseMove, end_position,
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
        release = mouse_event(
            QMouseEvent.Type.MouseButtonRelease, end_position,
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
        # The press is handled by the label, the move and release may be
        # delivered to the viewport after the press is ignored by the label.
        QApplication.sendEvent(self.label, press)
        QApplication.sendEvent(self.viewer.scroll_area.viewport(), move)
        QApplication.sendEvent(self.viewer.scroll_area.viewport(), release)
        self.app.processEvents()
        self.assertGreater(horizontal_bar.value(), 0)
        self.assertGreater(vertical_bar.value(), 0)


if __name__ == '__main__':
    unittest.main()
