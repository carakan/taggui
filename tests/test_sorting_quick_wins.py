"""Tests for image list sorting and small quick wins."""

import os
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
from PySide6.QtGui import QImage, QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402


class SortingAndQuickWinsTestCase(unittest.TestCase):
    """Three images with different names, tags, sizes and dates."""

    # File name -> (size, tags)
    images = {
        'a.png': ((3000, 500), 'dog'),
        'b.png': ((1000, 1000), 'dog, red, blue, green, yellow, purple'),
        'c.png': ((600, 1000), 'dog, red'),
    }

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
        for index, (name, ((width, height), tags)) in enumerate(
                self.images.items()):
            image = QImage(width, height, QImage.Format.Format_RGB32)
            image.fill(Qt.GlobalColor.red)
            image.save(str(self.root / name))
            (self.root / name).with_suffix('.txt').write_text(tags)
            # Give every image a distinct modification time.
            timestamp = 1000 + index * 1000
            os.utime(self.root / name, (timestamp, timestamp))
        from utils.settings import get_settings
        settings = get_settings()
        for key in ('image_list_sort_by', 'image_list_sort_order',
                    'find_text'):
            settings.remove(key)
        from widgets.main_window import MainWindow
        self.main_window = MainWindow(self.app)
        self.main_window.load_directory(self.root)
        self.app.processEvents()
        self.image_list = self.main_window.image_list
        self.image_list_model = self.main_window.image_list_model
        self.viewer = self.main_window.image_viewer
        self.label = self.viewer.image_label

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

    def sorted_image_names(self):
        return [image.path.name for image in self.image_list_model.images]

    def set_sort(self, sort_by: str, sort_order: str):
        self.image_list.sort_by_combo_box.setCurrentText(sort_by)
        self.image_list.sort_order_combo_box.setCurrentText(sort_order)
        self.image_list.apply_current_sort()
        self.app.processEvents()


class ImageSortingTest(SortingAndQuickWinsTestCase):
    def test_sort_by_name(self):
        self.set_sort('Name', 'Ascending')
        self.assertEqual(self.sorted_image_names(),
                         ['a.png', 'b.png', 'c.png'])
        self.set_sort('Name', 'Descending')
        self.assertEqual(self.sorted_image_names(),
                         ['c.png', 'b.png', 'a.png'])

    def test_sort_by_file_size(self):
        self.set_sort('File size', 'Ascending')
        names = self.sorted_image_names()
        sizes = [(self.root / name).stat().st_size for name in names]
        self.assertEqual(sizes, sorted(sizes))
        self.assertEqual(names[0], 'c.png')

    def test_sort_by_modified_time(self):
        self.set_sort('Modified time', 'Descending')
        self.assertEqual(self.sorted_image_names(),
                         ['c.png', 'b.png', 'a.png'])

    def test_sort_by_resolution(self):
        self.set_sort('Image resolution', 'Ascending')
        self.assertEqual(self.sorted_image_names(),
                         ['c.png', 'b.png', 'a.png'])

    def test_sort_by_tag_count(self):
        self.set_sort('Tag count', 'Ascending')
        self.assertEqual(self.sorted_image_names(),
                         ['a.png', 'c.png', 'b.png'])

    def test_sort_by_token_count(self):
        self.set_sort('Token count', 'Ascending')
        names = self.sorted_image_names()
        tags = {name: (self.root / name).with_suffix('.txt').read_text()
                for name in names}
        token_counts = [self.image_list_model.tokenizer.count_tokens(
            tags[name]) for name in names]
        self.assertEqual(token_counts, sorted(token_counts))
        self.assertEqual(names[0], 'a.png')
        self.assertEqual(names[-1], 'b.png')

    def test_sorting_keeps_the_current_and_selected_images(self):
        selection_model = self.image_list.list_view.selectionModel()
        for row in (0, 2):
            selection_model.select(
                self.main_window.proxy_image_list_model.index(row, 0),
                selection_model.SelectionFlag.Select)
        current_image = self.main_window.proxy_image_list_model.index(
            1, 0).data(Qt.ItemDataRole.UserRole)
        selection_model.setCurrentIndex(
            self.main_window.proxy_image_list_model.index(1, 0),
            selection_model.SelectionFlag.NoUpdate)
        self.set_sort('Name', 'Descending')
        self.assertEqual(
            self.image_list.list_view.currentIndex().data(
                Qt.ItemDataRole.UserRole).path,
            current_image.path)
        selected = {index.data(Qt.ItemDataRole.UserRole).path
                    for index in self.image_list.list_view.selectedIndexes()}
        self.assertEqual(selected, {
            self.root / 'a.png', self.root / 'c.png'})

    def test_sort_is_applied_when_the_directory_is_loaded(self):
        self.image_list.sort_by_combo_box.setCurrentText('Name')
        self.image_list.sort_order_combo_box.setCurrentText('Descending')
        self.main_window.load_directory(self.root)
        self.assertEqual(self.sorted_image_names(),
                         ['c.png', 'b.png', 'a.png'])

    def test_sort_settings_are_saved(self):
        self.image_list.sort_by_combo_box.setCurrentText('Tag count')
        self.image_list.sort_order_combo_box.setCurrentText('Descending')
        from utils.settings import get_settings
        settings = get_settings()
        self.assertEqual(settings.value('image_list_sort_by'), 'Tag count')
        self.assertEqual(settings.value('image_list_sort_order'),
                         'Descending')


class SmallQuickWinsTest(SortingAndQuickWinsTestCase):
    def test_typed_filter_is_kept_when_the_all_tags_selection_is_cleared(self):
        all_tags_list = self.main_window.all_tags_editor.all_tags_list
        proxy_tag_model = all_tags_list.model()
        for row in range(proxy_tag_model.rowCount()):
            index = proxy_tag_model.index(row, 0)
            if index.data(Qt.ItemDataRole.UserRole)[0] == 'dog':
                selection_model = all_tags_list.selectionModel()
                selection_model.select(
                    index, selection_model.SelectionFlag.ClearAndSelect)
                break
        self.app.processEvents()
        self.assertTrue(all_tags_list.selectionModel().hasSelection())
        self.assertEqual(self.image_list.filter_line_edit.text(),
                         'tag:"dog"')
        self.image_list.filter_line_edit.setText('tag:"dog" AND')
        QTest.qWait(250)
        self.app.processEvents()
        self.assertEqual(self.image_list.filter_line_edit.text(),
                         'tag:"dog" AND')
        self.assertFalse(
            all_tags_list.suppress_filter_on_selection_change)

    def test_the_remembered_find_text_is_selected(self):
        from dialogs.find_and_replace_dialog import FindAndReplaceDialog
        from utils.settings import get_settings
        get_settings().setValue('find_text', 'cat')
        dialog = FindAndReplaceDialog(self.main_window,
                                      self.image_list_model)
        dialog.show()
        self.app.processEvents()
        self.assertTrue(dialog.find_text_line_edit.hasSelectedText())
        self.assertEqual(dialog.find_text_line_edit.selectedText(), 'cat')
        dialog.close()
        dialog.deleteLater()

    def test_token_counts_are_cached_and_batched(self):
        tokenizer = self.image_list_model.tokenizer
        tokenizer.token_counts.clear()
        captions = ['dog', 'dog, red', 'dog, red, blue']
        tokenizer.cache_token_counts(captions)
        for caption in captions:
            self.assertIn(caption, tokenizer.token_counts)
        self.assertEqual(tokenizer.token_counts['dog'], 1)
        self.assertEqual(tokenizer.count_tokens('dog'), 1)

    def test_tokens_filter_uses_the_cache(self):
        tokenizer = self.image_list_model.tokenizer
        tokenizer.token_counts.clear()
        self.image_list.filter_line_edit.setText('tokens:>2')
        self.main_window.apply_image_list_filter()
        self.app.processEvents()
        proxy_model = self.main_window.proxy_image_list_model
        visible_tags = {
            tuple(proxy_model.index(row, 0).data(
                Qt.ItemDataRole.UserRole).tags)
            for row in range(proxy_model.rowCount())}
        self.assertTrue(visible_tags)
        for tags in visible_tags:
            caption = self.image_list.list_view.tag_separator.join(tags)
            self.assertIn(caption, tokenizer.token_counts)

    def test_double_click_resets_the_zoom(self):
        self.show_main_window()
        self.viewer.zoom_original()
        for _ in range(3):
            self.viewer.zoom_in()
        self.app.processEvents()
        self.assertFalse(self.label.is_zoom_to_fit)
        event = QMouseEvent(
            QMouseEvent.Type.MouseButtonDblClick, QPointF(100, 100),
            QPointF(100, 100), Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(self.label, event)
        self.app.processEvents()
        self.assertTrue(self.label.is_zoom_to_fit)
        self.assertEqual(
            self.viewer.scroll_area.horizontalScrollBar().value(), 0)
        self.assertEqual(
            self.viewer.scroll_area.verticalScrollBar().value(), 0)

    def test_pan_methods_scroll_the_zoomed_image(self):
        self.show_main_window()
        self.viewer.zoom_original()
        for _ in range(3):
            self.viewer.zoom_in()
        self.app.processEvents()
        horizontal_bar = self.viewer.scroll_area.horizontalScrollBar()
        vertical_bar = self.viewer.scroll_area.verticalScrollBar()
        horizontal_bar.setValue(0)
        vertical_bar.setValue(0)
        self.viewer.pan_right()
        self.assertGreater(horizontal_bar.value(), 0)
        self.viewer.pan_down()
        self.assertGreater(vertical_bar.value(), 0)
        horizontal_value = horizontal_bar.value()
        self.viewer.pan_left()
        self.assertLess(horizontal_bar.value(), horizontal_value)
        vertical_value = vertical_bar.value()
        self.viewer.pan_up()
        self.assertLess(vertical_bar.value(), vertical_value)

    def test_right_click_keeps_the_current_image(self):
        self.main_window.proxy_image_list_model.index(1, 0)
        selection_model = self.image_list.list_view.selectionModel()
        selection_model.setCurrentIndex(
            self.main_window.proxy_image_list_model.index(1, 0),
            selection_model.SelectionFlag.ClearAndSelect)
        current_before = self.image_list.list_view.currentIndex()
        index = self.main_window.proxy_image_list_model.index(1, 0)
        position = self.image_list.list_view.visualRect(index).center()
        event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress, QPointF(position),
            QPointF(position), Qt.MouseButton.RightButton,
            Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier)
        self.image_list.list_view.mousePressEvent(event)
        self.assertEqual(self.image_list.list_view.currentIndex(),
                         current_before)

    def test_dock_layouts_are_saved_on_close(self):
        self.show_main_window()
        self.main_window._snapshot_current_dock_state()
        self.main_window.close()
        from utils.settings import get_settings
        settings = get_settings()
        self.assertTrue(
            settings.contains('expanded_dock_state')
            or settings.contains('normal_dock_state'))
        self.assertTrue(settings.contains('window_state'))

    def test_expanded_window_state_helper(self):
        from PySide6.QtCore import Qt
        from widgets.main_window import MainWindow
        self.assertTrue(MainWindow._window_state_is_expanded(
            Qt.WindowState.WindowMaximized))
        self.assertTrue(MainWindow._window_state_is_expanded(
            Qt.WindowState.WindowFullScreen))
        self.assertFalse(MainWindow._window_state_is_expanded(
            Qt.WindowState.WindowNoState))


if __name__ == '__main__':
    unittest.main()
