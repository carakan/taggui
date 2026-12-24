"""Tests for the right-click tag menus of the image tags and all tags lists."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / 'taggui'))
sys.path.insert(0, str(Path(__file__).parent))

# The tests use settings of their own, to keep away from the ones
# of the user.
import settings_isolation  # noqa: E402,F401

from PySide6.QtCore import QItemSelectionModel, Qt  # noqa: E402
from PySide6.QtGui import (QContextMenuEvent, QMouseEvent)  # noqa: E402
from PySide6.QtWidgets import (QApplication, QDialog,  # noqa: E402
                               QMessageBox)


class FakeRenameDialog:
    """Auto-accepts the rename dialog with the given name and scope."""

    next_new_name = 'renamed'
    next_scope = None

    def __init__(self, parent, old_tags, scope_options=None):
        self.parent = parent
        self.old_tags = list(old_tags)
        self.scope_options = list(scope_options or [])
        self.new_name = FakeRenameDialog.next_new_name
        scope = FakeRenameDialog.next_scope
        if scope is None and self.scope_options:
            scope = self.scope_options[0]
        self.scope = scope

    def exec(self):
        return QDialog.DialogCode.Accepted

    def get_new_name(self):
        return self.new_name

    def get_scope(self):
        return self.scope


class TagContextMenuTest(unittest.TestCase):
    """The right-click menus that copy, delete and rename tags."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.app = QApplication.instance() or QApplication([])
        from PySide6.QtWidgets import QMessageBox as MsgBox

        from widgets.main_window import MainWindow

        # Modal message boxes would block the tests.
        self.original_information = MsgBox.information
        self.original_critical = MsgBox.critical
        MsgBox.information = staticmethod(
            lambda *args, **kwargs: MsgBox.StandardButton.Ok)
        MsgBox.critical = staticmethod(
            lambda *args, **kwargs: MsgBox.StandardButton.Ok)
        for index in range(3):
            (self.root / f'i{index}.jpg').write_bytes(b'\xff\xd8\xff\xe0fake')
            (self.root / f'i{index}.txt').write_text(
                f'tag{index}, shared')
        self.main_window = MainWindow(self.app)
        self.main_window.load_directory(self.root)
        self.app.processEvents()
        self.image_list_model = self.main_window.image_list_model
        self.image_tags_editor = self.main_window.image_tags_editor
        self.image_tags_list = self.image_tags_editor.image_tags_list
        self.all_tags_editor = self.main_window.all_tags_editor
        self.all_tags_list = self.all_tags_editor.all_tags_list

        # The `Filter images for tag` click action would filter the image
        # list when a tag is selected in the all tags list.
        from widgets.all_tags_editor import ClickAction
        click_action_combo = self.all_tags_editor.click_action_combo_box
        self.original_click_action = click_action_combo.currentText()
        click_action_combo.setCurrentText(ClickAction.ADD_TO_SELECTED.value)

        self.image_tags_editor_module = sys.modules[
            'widgets.image_tags_editor']
        self.all_tags_editor_module = sys.modules['widgets.all_tags_editor']
        self._original_image_dialog = (
            self.image_tags_editor_module.RenameTagDialog)
        self._original_all_dialog = (
            self.all_tags_editor_module.RenameTagDialog)
        self._original_image_confirm = (
            self.image_tags_editor_module.get_confirmation_dialog_reply)
        self._original_all_confirm = (
            self.all_tags_editor_module.get_confirmation_dialog_reply)
        self.image_tags_editor_module.RenameTagDialog = FakeRenameDialog
        self.all_tags_editor_module.RenameTagDialog = FakeRenameDialog
        self.image_tags_editor_module.get_confirmation_dialog_reply = (
            lambda title, question: MsgBox.StandardButton.Yes)
        self.all_tags_editor_module.get_confirmation_dialog_reply = (
            lambda title, question: MsgBox.StandardButton.Yes)
        FakeRenameDialog.next_new_name = 'renamed'
        FakeRenameDialog.next_scope = None

    def tearDown(self):
        from PySide6.QtWidgets import QMessageBox as MsgBox

        MsgBox.information = self.original_information
        MsgBox.critical = self.original_critical
        self.image_tags_editor_module.RenameTagDialog = (
            self._original_image_dialog)
        self.all_tags_editor_module.RenameTagDialog = (
            self._original_all_dialog)
        self.image_tags_editor_module.get_confirmation_dialog_reply = (
            self._original_image_confirm)
        self.all_tags_editor_module.get_confirmation_dialog_reply = (
            self._original_all_confirm)
        self.all_tags_editor.click_action_combo_box.setCurrentText(
            self.original_click_action)
        self.main_window.close()
        self.directory.cleanup()

    # --- Helpers ---

    def select_current_image(self, proxy_row: int):
        index = self.main_window.proxy_image_list_model.index(proxy_row, 0)
        self.main_window.image_list_selection_model.setCurrentIndex(
            index, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.app.processEvents()

    def select_image_tag(self, tag: str):
        model = self.image_tags_list.model()
        self.image_tags_list.selectionModel().clearSelection()
        for row in range(model.rowCount()):
            index = model.index(row, 0)
            if index.data(Qt.ItemDataRole.DisplayRole) == tag:
                self.image_tags_list.selectionModel().select(
                    index, QItemSelectionModel.SelectionFlag.Select)
                break
        self.app.processEvents()

    def select_all_tag(self, tag: str):
        model = self.all_tags_list.model()
        self.all_tags_list.selectionModel().clearSelection()
        for row in range(model.rowCount()):
            index = model.index(row, 0)
            if index.data(Qt.ItemDataRole.UserRole)[0] == tag:
                self.all_tags_list.selectionModel().select(
                    index, QItemSelectionModel.SelectionFlag.Select)
                break
        self.app.processEvents()

    def trigger_menu(self, tags_list, action_text: str):
        menu = tags_list.create_tag_menu()
        actions = [a for a in menu.actions() if a.text() == action_text]
        self.assertTrue(actions, f'Menu has no action {action_text!r}')
        actions[0].trigger()
        self.app.processEvents()

    def send_context_menu(self, tags_list, row: int = 0):
        index = tags_list.model().index(row, 0)
        tags_list.scrollTo(index)
        pos = tags_list.visualRect(index).center()
        event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos,
                                  tags_list.mapToGlobal(pos))
        tags_list.contextMenuEvent(event)
        self.app.processEvents()

    def send_left_click(self, tags_list, row: int = 0):
        index = tags_list.model().index(row, 0)
        tags_list.scrollTo(index)
        pos = tags_list.visualRect(index).center()
        event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress, pos, pos,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier)
        tags_list.mousePressEvent(event)
        self.app.processEvents()

    def image_tags(self, image_index: int) -> list[str]:
        return self.image_list_model.images[image_index].tags

    # --- Image tags list ---

    def test_image_tags_menu_options(self):
        menu = self.image_tags_list.create_tag_menu()
        self.assertEqual(
            [action.text() for action in menu.actions()],
            ['Copy Tag to Clipboard', 'Delete Tag from Photo',
             'Delete Tag Globally', 'Edit Tag Name...'])

    def test_image_tags_right_click_shows_menu(self):
        self.select_current_image(0)
        called = []
        self.image_tags_list.show_tag_menu = lambda pos: called.append(pos)
        self.send_context_menu(self.image_tags_list, row=0)
        self.assertTrue(called)

    def test_image_tags_left_click_does_not_show_menu(self):
        self.select_current_image(0)
        called = []
        self.image_tags_list.show_tag_menu = lambda pos: called.append(pos)
        self.send_left_click(self.image_tags_list, row=0)
        self.assertFalse(called)

    def test_image_tags_right_click_selects_unselected_tag(self):
        self.select_current_image(0)
        self.image_tags_list.selectionModel().clearSelection()
        self.app.processEvents()
        self.image_tags_list.show_tag_menu = lambda pos: None
        self.send_context_menu(self.image_tags_list, row=1)
        self.assertEqual(self.image_tags_list.get_selected_tags(), ['shared'])

    def test_image_tags_copy_tag(self):
        self.select_current_image(0)
        self.select_image_tag('tag0')
        self.trigger_menu(self.image_tags_list, 'Copy Tag to Clipboard')
        self.assertEqual(QApplication.clipboard().text(), 'tag0')

    def test_image_tags_delete_from_photo(self):
        self.select_current_image(0)
        self.select_image_tag('shared')
        self.trigger_menu(self.image_tags_list, 'Delete Tag from Photo')
        self.assertNotIn('shared', self.image_tags(0))
        self.assertIn('shared', self.image_tags(1))
        self.assertIn('shared', self.image_tags(2))

    def test_image_tags_delete_globally(self):
        self.select_current_image(0)
        self.select_image_tag('shared')
        self.trigger_menu(self.image_tags_list, 'Delete Tag Globally')
        for image_index in range(3):
            self.assertNotIn('shared', self.image_tags(image_index))

    def test_image_tags_edit_tag_in_selected_images(self):
        FakeRenameDialog.next_new_name = 'common'
        FakeRenameDialog.next_scope = None  # The first scope option.
        self.select_current_image(0)
        self.select_image_tag('shared')
        self.trigger_menu(self.image_tags_list, 'Edit Tag Name...')
        self.assertIn('common', self.image_tags(0))
        self.assertNotIn('shared', self.image_tags(0))
        self.assertIn('shared', self.image_tags(1))

    def test_image_tags_edit_tag_in_all_images(self):
        from models.image_list_model import Scope

        FakeRenameDialog.next_new_name = 'common'
        FakeRenameDialog.next_scope = Scope.ALL_IMAGES
        self.select_current_image(0)
        self.select_image_tag('shared')
        self.trigger_menu(self.image_tags_list, 'Edit Tag Name...')
        for image_index in range(3):
            self.assertIn('common', self.image_tags(image_index))
            self.assertNotIn('shared', self.image_tags(image_index))

    # --- All tags list ---

    def test_all_tags_menu_options(self):
        menu = self.all_tags_list.create_tag_menu()
        self.assertEqual(
            [action.text() for action in menu.actions()],
            ['Copy Tag to Clipboard', 'Delete Tag from Selected Images',
             'Delete Tag Globally', 'Edit Tag Name...'])

    def test_all_tags_right_click_shows_menu(self):
        called = []
        self.all_tags_list.show_tag_menu = lambda pos: called.append(pos)
        self.send_context_menu(self.all_tags_list, row=0)
        self.assertTrue(called)

    def test_all_tags_right_click_does_not_add_tag(self):
        # Even with the `Add tag to selected images` click action, a right
        # click only opens the menu.
        self.select_current_image(0)
        before = self.image_tags(0).copy()
        index = self.all_tags_list.model().index(0, 0)
        pos = self.all_tags_list.visualRect(index).center()
        event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress, pos, pos,
            Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier)
        self.all_tags_list.mousePressEvent(event)
        self.app.processEvents()
        self.assertEqual(self.image_tags(0), before)

    def test_all_tags_left_click_does_not_show_menu(self):
        called = []
        self.all_tags_list.show_tag_menu = lambda pos: called.append(pos)
        self.send_left_click(self.all_tags_list, row=0)
        self.assertFalse(called)

    def test_all_tags_copy_tag(self):
        self.select_all_tag('tag0')
        self.trigger_menu(self.all_tags_list, 'Copy Tag to Clipboard')
        self.assertEqual(QApplication.clipboard().text(), 'tag0')

    def test_all_tags_delete_from_selected_images(self):
        self.select_current_image(0)
        self.select_all_tag('shared')
        self.trigger_menu(self.all_tags_list,
                          'Delete Tag from Selected Images')
        self.assertNotIn('shared', self.image_tags(0))
        self.assertIn('shared', self.image_tags(1))
        self.assertIn('shared', self.image_tags(2))

    def test_all_tags_delete_globally(self):
        self.select_all_tag('shared')
        self.trigger_menu(self.all_tags_list, 'Delete Tag Globally')
        for image_index in range(3):
            self.assertNotIn('shared', self.image_tags(image_index))

    def test_all_tags_edit_tag(self):
        from models.image_list_model import Scope

        FakeRenameDialog.next_new_name = 'common'
        FakeRenameDialog.next_scope = Scope.ALL_IMAGES
        self.select_all_tag('shared')
        self.trigger_menu(self.all_tags_list, 'Edit Tag Name...')
        for image_index in range(3):
            self.assertIn('common', self.image_tags(image_index))
            self.assertNotIn('shared', self.image_tags(image_index))


if __name__ == '__main__':
    unittest.main()
