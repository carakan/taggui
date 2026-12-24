import sys
from pathlib import Path

from PySide6.QtCore import (QEvent, QKeyCombination, QModelIndex, QTimer, QUrl,
                            Qt, Slot)
from PySide6.QtGui import (QAction, QCloseEvent, QDesktopServices, QIcon,
                           QKeySequence, QShortcut)
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog,
                               QInputDialog, QLineEdit, QMainWindow, QMenu,
                               QMessageBox, QStackedWidget, QToolBar,
                               QVBoxLayout, QWidget)

from dialogs.batch_reorder_tags_dialog import BatchReorderTagsDialog
from dialogs.find_and_replace_dialog import FindAndReplaceDialog
from dialogs.settings_dialog import SettingsDialog
from models.image_list_model import ImageListModel
from models.image_tag_list_model import ImageTagListModel
from models.proxy_image_list_model import ProxyImageListModel
from models.tag_counter_model import TagCounterModel
from utils.big_widgets import BigPushButton
from utils.image import Image
from utils.key_press_forwarder import KeyPressForwarder
from utils.recent_directories import (add_recent_directory,
                                      clear_recent_directories,
                                      get_recent_directories,
                                      remove_missing_directories)
from utils.settings import DEFAULT_SETTINGS, get_settings, get_tag_separator
from utils.shortcut_remover import ShortcutRemover
from utils.git_info import GitCaptionState
from utils.token_counter import TokenCounter
from utils.utils import get_resource_path, pluralize
from widgets.all_tags_editor import AllTagsEditor
from widgets.image_info_overlay import ImageInfo, get_caption_path
from widgets.image_list import ImageList
from widgets.image_tags_editor import ImageTagsEditor
from widgets.image_viewer import ImageViewer
from widgets.llm_tagger import LlmTagger, TagScope
from widgets.utilities import Utilities

# The window icon. macOS reads the `.icns` file, the other platforms the
# `.ico` file.
if sys.platform == 'darwin':
    ICON_PATH = Path('images/icon.icns')
else:
    ICON_PATH = Path('images/icon.ico')
GITHUB_REPOSITORY_URL = 'https://github.com/jhc13/taggui'
# The number of selected images shown in the overlay on the large image.
MAX_OVERLAY_IMAGES = 12
# The delay before the image list filter is applied after the text changes.
IMAGE_LIST_FILTER_DELAY_MS = 150


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = get_settings()
        # The path of the currently loaded directory. This is set later when a
        # directory is loaded.
        self.directory_path = None
        # The text that is highlighted in the displayed tags. It is added to
        # the image list filter as a clause that the user can modify.
        self.tag_search_text = ''
        # Remember the panel (dock) layout separately for the "expanded"
        # (maximized / full screen) and the "normal" window, because Qt only
        # stores one layout for both modes.
        self._expanded_dock_state = None
        self._normal_dock_state = None
        self._dock_state_tracking_ready = False
        self._suppress_dock_snapshot = False
        self._pending_dock_restore = None
        self._dock_state_snapshot_timer = QTimer(self)
        self._dock_state_snapshot_timer.setSingleShot(True)
        self._dock_state_snapshot_timer.setInterval(300)
        self._dock_state_snapshot_timer.timeout.connect(
            self._snapshot_current_dock_state)
        self._dock_settle_timer = QTimer(self)
        self._dock_settle_timer.setSingleShot(True)
        self._dock_settle_timer.setInterval(150)
        self._dock_settle_timer.timeout.connect(self._on_window_settled)
        image_list_image_width = self.settings.value(
            'image_list_image_width',
            defaultValue=DEFAULT_SETTINGS['image_list_image_width'], type=int)
        tag_separator = get_tag_separator()
        tokenizer = TokenCounter()
        self.image_list_model = ImageListModel(image_list_image_width,
                                               tag_separator, tokenizer)
        self.proxy_image_list_model = ProxyImageListModel(
            self.image_list_model, tokenizer, tag_separator)
        self.image_list_model.proxy_image_list_model = (
            self.proxy_image_list_model)
        self.tag_counter_model = TagCounterModel()
        self.image_tag_list_model = ImageTagListModel()

        self.setWindowIcon(QIcon(str(get_resource_path(ICON_PATH))))
        # Not setting this results in some ugly colors.
        self.setPalette(self.app.style().standardPalette())
        # The font size must be set before creating the widgets to ensure that
        # everything has the correct font size.
        self.set_font_size()
        self.image_viewer = ImageViewer(self.proxy_image_list_model)
        self.image_viewer.zoom.connect(self.zoom)
        # The git state of the dataset, used to show the caption changes.
        self.git_caption_state = GitCaptionState()
        # The overlay is updated after the current change is finished, so
        # that the caption file has been written to disk by then.
        self.image_info_timer = QTimer(self)
        self.image_info_timer.setSingleShot(True)
        self.image_info_timer.setInterval(0)
        self.image_info_timer.timeout.connect(self.update_image_info_overlay)
        # The filter is applied after the user stops typing, so that the
        # image list does not flicker on every keystroke.
        self.filter_timer = QTimer(self)
        self.filter_timer.setSingleShot(True)
        self.filter_timer.setInterval(IMAGE_LIST_FILTER_DELAY_MS)
        self.filter_timer.timeout.connect(self.apply_image_list_filter)
        self.create_central_widget()
        self.toolbar = QToolBar('Main toolbar', self)
        self.toolbar.setObjectName('Main toolbar')
        self.toolbar.setFloatable(True)
        self.toolbar.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(self.toolbar)
        self.zoom_fit_best_action = QAction('Zoom to fit', self)
        self.zoom_fit_best_action.setCheckable(True)
        self.zoom_fit_best_action.setToolTip(
            'Zoom to fit (Ctrl/Cmd+wheel or pinch)')
        self.toolbar.addAction(self.zoom_fit_best_action)
        self.zoom_in_action = QAction('Zoom in', self)
        self.zoom_in_action.setToolTip(
            'Zoom in (Ctrl/Cmd+wheel up or pinch)')
        self.toolbar.addAction(self.zoom_in_action)
        self.zoom_original_action = QAction('Original size', self)
        self.zoom_original_action.setCheckable(True)
        self.zoom_original_action.setToolTip(
            'Original size (middle click)')
        self.toolbar.addAction(self.zoom_original_action)
        self.zoom_out_action = QAction('Zoom out', self)
        self.zoom_out_action.setToolTip(
            'Zoom out (Ctrl/Cmd+wheel down or pinch)')
        self.toolbar.addAction(self.zoom_out_action)
        self.toolbar.addSeparator()
        self.image_list = ImageList(self.proxy_image_list_model,
                                    tag_separator, image_list_image_width)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea,
                           self.image_list)
        self.image_tags_editor = ImageTagsEditor(
            self.proxy_image_list_model, self.tag_counter_model,
            self.image_tag_list_model, self.image_list_model, self.image_list,
            tokenizer, tag_separator)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                           self.image_tags_editor)
        self.all_tags_editor = AllTagsEditor(self.tag_counter_model)
        self.tag_counter_model.all_tags_list = (self.all_tags_editor
                                                .all_tags_list)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                           self.all_tags_editor)
        self.llm_tagger = LlmTagger(self.image_list_model, self.image_list)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                           self.llm_tagger)
        self.utilities = Utilities(self.image_list_model)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                           self.utilities)
        # The utilities panel is updated after the current change, because
        # the tag counts change with it.
        self.utilities_timer = QTimer(self)
        self.utilities_timer.setSingleShot(True)
        self.utilities_timer.setInterval(0)
        self.utilities_timer.timeout.connect(self.utilities.refresh)
        self.tabifyDockWidget(self.all_tags_editor, self.llm_tagger)
        self.tabifyDockWidget(self.llm_tagger, self.utilities)
        self.all_tags_editor.raise_()
        # Set default widths for the dock widgets.
        # Temporarily set a size for the window so that the dock widgets can be
        # expanded to their default widths. If the window geometry was
        # previously saved, it will be restored later.
        self.resize(image_list_image_width * 8,
                    int(image_list_image_width * 4.5))
        self.resizeDocks([self.image_list, self.image_tags_editor,
                          self.all_tags_editor],
                         [int(image_list_image_width * 2.5)] * 3,
                         Qt.Orientation.Horizontal)
        # Record deliberate panel-splitter drags.
        for dock in self.get_dock_widgets():
            dock.installEventFilter(self)
        # Disable some widgets until a directory is loaded.
        self.image_tags_editor.tag_input_box.setDisabled(True)
        self.llm_tagger.start_cancel_button.setDisabled(True)
        self.reload_directory_action = QAction('Reload Directory', parent=self)
        self.reload_directory_action.setDisabled(True)
        self.undo_action = QAction('Undo', parent=self)
        self.redo_action = QAction('Redo', parent=self)
        self.toggle_toolbar_action = QAction('Toolbar', parent=self)
        self.toggle_image_list_action = QAction('Images', parent=self)
        self.toggle_image_tags_editor_action = QAction('Image Tags',
                                                       parent=self)
        self.toggle_all_tags_editor_action = QAction('All Tags', parent=self)
        self.toggle_llm_tagger_action = QAction('AI Tagger', parent=self)
        self.toggle_utilities_action = QAction('Utilities', parent=self)
        self.create_menus()

        self.image_list_selection_model = (self.image_list.list_view
                                           .selectionModel())
        self.image_list_model.image_list_selection_model = (
            self.image_list_selection_model)
        self.connect_toolbar_signals()
        self.connect_image_list_signals()
        self.connect_image_tags_editor_signals()
        self.connect_all_tags_editor_signals()
        self.connect_llm_tagger_signals()
        # Forward any unhandled image changing key presses to the image list.
        key_press_forwarder = KeyPressForwarder(
            parent=self, target=self.image_list.list_view,
            keys_to_forward=(Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp,
                             Qt.Key.Key_PageDown, Qt.Key.Key_Home,
                             Qt.Key.Key_End))
        self.installEventFilter(key_press_forwarder)
        # Remove the Ctrl+Z shortcut from text input boxes to prevent it from
        # conflicting with the undo action.
        ctrl_z = QKeyCombination(Qt.KeyboardModifier.ControlModifier,
                                 key=Qt.Key.Key_Z)
        ctrl_y = QKeyCombination(Qt.KeyboardModifier.ControlModifier,
                                 key=Qt.Key.Key_Y)
        shortcut_remover = ShortcutRemover(parent=self,
                                           shortcuts=(ctrl_z, ctrl_y))
        self.image_list.filter_line_edit.installEventFilter(shortcut_remover)
        self.image_tags_editor.tag_input_box.installEventFilter(
            shortcut_remover)
        self.all_tags_editor.filter_line_edit.installEventFilter(
            shortcut_remover)
        # Set keyboard shortcuts.
        focus_filter_images_box_shortcut = QShortcut(
            QKeySequence('Alt+F'), self)
        focus_filter_images_box_shortcut.activated.connect(
            self.image_list.raise_)
        focus_filter_images_box_shortcut.activated.connect(
            self.image_list.filter_line_edit.setFocus)
        focus_add_tag_box_shortcut = QShortcut(QKeySequence('Alt+A'), self)
        focus_add_tag_box_shortcut.activated.connect(
            self.image_tags_editor.raise_)
        focus_add_tag_box_shortcut.activated.connect(
            self.image_tags_editor.tag_input_box.setFocus)
        focus_image_tags_list_shortcut = QShortcut(QKeySequence('Alt+I'), self)
        focus_image_tags_list_shortcut.activated.connect(
            self.image_tags_editor.raise_)
        focus_image_tags_list_shortcut.activated.connect(
            self.image_tags_editor.image_tags_list.setFocus)
        focus_image_tags_list_shortcut.activated.connect(
            self.image_tags_editor.select_first_tag)
        focus_search_tags_box_shortcut = QShortcut(QKeySequence('Alt+S'), self)
        focus_search_tags_box_shortcut.activated.connect(
            self.all_tags_editor.raise_)
        focus_search_tags_box_shortcut.activated.connect(
            self.all_tags_editor.filter_line_edit.setFocus)
        focus_caption_button_shortcut = QShortcut(QKeySequence('Alt+C'), self)
        focus_caption_button_shortcut.activated.connect(
            self.llm_tagger.raise_)
        focus_caption_button_shortcut.activated.connect(
            self.llm_tagger.start_cancel_button.setFocus)
        go_to_previous_image_shortcut = QShortcut(QKeySequence('Ctrl+Up'),
                                                  self)
        go_to_previous_image_shortcut.activated.connect(
            self.image_list.go_to_previous_image)
        go_to_next_image_shortcut = QShortcut(QKeySequence('Ctrl+Down'), self)
        go_to_next_image_shortcut.activated.connect(
            self.image_list.go_to_next_image)
        jump_to_first_untagged_image_shortcut = QShortcut(
            QKeySequence('Ctrl+J'), self)
        jump_to_first_untagged_image_shortcut.activated.connect(
            self.image_list.jump_to_first_untagged_image)
        reset_image_zoom_shortcut = QShortcut(QKeySequence('Ctrl+0'), self)
        reset_image_zoom_shortcut.activated.connect(
            self.image_viewer.reset_view)
        zoom_in_shortcut = QShortcut(QKeySequence('Ctrl++'), self)
        zoom_in_shortcut.activated.connect(self.image_viewer.zoom_in)
        zoom_out_shortcut = QShortcut(QKeySequence('Ctrl+-'), self)
        zoom_out_shortcut.activated.connect(self.image_viewer.zoom_out)
        pan_image_left_shortcut = QShortcut(QKeySequence('Alt+Left'), self)
        pan_image_left_shortcut.activated.connect(
            self.image_viewer.pan_left)
        pan_image_right_shortcut = QShortcut(QKeySequence('Alt+Right'), self)
        pan_image_right_shortcut.activated.connect(
            self.image_viewer.pan_right)
        pan_image_up_shortcut = QShortcut(QKeySequence('Alt+Up'), self)
        pan_image_up_shortcut.activated.connect(self.image_viewer.pan_up)
        pan_image_down_shortcut = QShortcut(QKeySequence('Alt+Down'), self)
        pan_image_down_shortcut.activated.connect(self.image_viewer.pan_down)
        self.restore()
        self._seed_dock_states()
        self.image_tags_editor.tag_input_box.setFocus()

    def get_dock_widgets(self) -> list[QDockWidget]:
        return [self.image_list, self.image_tags_editor,
                self.all_tags_editor, self.llm_tagger, self.utilities]

    def closeEvent(self, event: QCloseEvent):
        """Save the window geometry and state before closing."""
        self.settings.setValue('geometry', self.saveGeometry())
        current_state = self.saveState()
        self.settings.setValue('window_state', current_state)
        # Keep the current mode's cached per-mode layout in sync with what is
        # on screen and persist both layouts.
        if self.isMaximized() or self.isFullScreen():
            self._expanded_dock_state = current_state
        else:
            self._normal_dock_state = current_state
        if self._expanded_dock_state:
            self.settings.setValue('expanded_dock_state',
                                   self._expanded_dock_state)
        if self._normal_dock_state:
            self.settings.setValue('normal_dock_state',
                                   self._normal_dock_state)
        super().closeEvent(event)

    @staticmethod
    def _window_state_is_expanded(states) -> bool:
        """Whether the given window state is maximized or full screen."""
        return bool(states & (Qt.WindowState.WindowMaximized
                              | Qt.WindowState.WindowFullScreen))

    def changeEvent(self, event: QEvent):
        if event.type() == QEvent.Type.WindowStateChange:
            self._handle_window_state_change(event)
        super().changeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # A resize of the main window makes Qt rescale the docks, which is
        # not a deliberate panel layout change, so pause the snapshots.
        if self._dock_state_tracking_ready:
            self._suppress_dock_snapshot = True
            self._dock_settle_timer.start()

    def eventFilter(self, obj, event):
        # A splitter drag resizes the docks but not the main window, so it
        # does not reach resizeEvent and is captured here.
        if (self._dock_state_tracking_ready
                and not self._suppress_dock_snapshot
                and event.type() == QEvent.Type.Resize
                and isinstance(obj, QDockWidget)
                and obj in self.get_dock_widgets()):
            self._dock_state_snapshot_timer.start()
        return super().eventFilter(obj, event)

    def _handle_window_state_change(self, event):
        """Queue the panel layout of the mode the window enters."""
        if not self._dock_state_tracking_ready or self.isMinimized():
            return
        was_expanded = self._window_state_is_expanded(event.oldState())
        is_expanded = self.isMaximized() or self.isFullScreen()
        if was_expanded == is_expanded:
            return
        target_state = (self._expanded_dock_state if is_expanded
                        else self._normal_dock_state)
        self._pending_dock_restore = (target_state, is_expanded)
        self._suppress_dock_snapshot = True
        self._dock_settle_timer.start()

    def _on_window_settled(self):
        pending = self._pending_dock_restore
        self._pending_dock_restore = None
        if pending is not None:
            state, expected_expanded = pending
            is_expanded = self.isMaximized() or self.isFullScreen()
            if state and is_expanded == expected_expanded:
                self.restoreState(state)
        QTimer.singleShot(
            0, lambda: setattr(self, '_suppress_dock_snapshot', False))

    def _snapshot_current_dock_state(self):
        if not self._dock_state_tracking_ready or self._suppress_dock_snapshot:
            return
        current_state = self.saveState()
        if self.isMaximized() or self.isFullScreen():
            self._expanded_dock_state = current_state
        else:
            self._normal_dock_state = current_state

    def _seed_dock_states(self):
        """Load the saved per-mode panel layouts and start tracking."""
        expanded = self.settings.value('expanded_dock_state', type=bytes)
        normal = self.settings.value('normal_dock_state', type=bytes)
        self._expanded_dock_state = expanded or None
        self._normal_dock_state = normal or None
        current_state = self.saveState()
        if self.isMaximized() or self.isFullScreen():
            self._expanded_dock_state = current_state
        else:
            self._normal_dock_state = current_state
        self._dock_state_tracking_ready = True

    def set_font_size(self):
        font = self.app.font()
        font_size = self.settings.value(
            'font_size', defaultValue=DEFAULT_SETTINGS['font_size'], type=int)
        font.setPointSize(font_size)
        self.app.setFont(font)

    def create_central_widget(self):
        central_widget = QStackedWidget()
        # Put the button inside a widget so that it will not fill up the entire
        # space.
        load_directory_widget = QWidget()
        load_directory_button = BigPushButton('Load Directory...')
        load_directory_button.clicked.connect(self.select_and_load_directory)
        QVBoxLayout(load_directory_widget).addWidget(
            load_directory_button, alignment=Qt.AlignmentFlag.AlignCenter)
        central_widget.addWidget(load_directory_widget)
        central_widget.addWidget(self.image_viewer)
        self.setCentralWidget(central_widget)

    def load_directory(self, path: Path, select_index: int = 0):
        self.directory_path = path.resolve()
        # The directory that is open is the one the app comes back to.
        self.settings.setValue('directory_path', str(self.directory_path))
        self.setWindowTitle(path.name)
        self.image_list_model.load_directory(path)
        self.image_list.apply_current_sort()
        self.image_list.filter_line_edit.clear()
        self.apply_image_list_filter()
        self.update_tag_highlighting('')
        self.all_tags_editor.filter_line_edit.clear()
        # Clear the current index first to make sure that the `currentChanged`
        # signal is emitted even if the image at the index is already selected.
        self.image_list_selection_model.clearCurrentIndex()
        self.image_list.list_view.setCurrentIndex(
            self.proxy_image_list_model.index(select_index, 0))
        self.centralWidget().setCurrentWidget(self.image_viewer)
        self.reload_directory_action.setDisabled(False)
        self.image_tags_editor.tag_input_box.setDisabled(False)
        self.llm_tagger.start_cancel_button.setDisabled(False)
        self.llm_tagger.set_directory_path(self.directory_path)
        self.utilities.set_directory_path(self.directory_path)
        self.git_caption_state.set_directory(self.directory_path)
        self.update_image_info_overlay()
        # The directory joins the list of the ones that were opened last.
        add_recent_directory(self.directory_path)
        self.update_recent_directories_menu()

    @Slot()
    def select_and_load_directory(self):
        initial_directory = (str(self.directory_path)
                             if self.directory_path else '')
        load_directory_path = QFileDialog.getExistingDirectory(
            parent=self, caption='Select directory to load images from',
            dir=initial_directory)
        if not load_directory_path:
            return
        self.load_directory(Path(load_directory_path))

    def update_recent_directories_menu(self):
        """Fills the `Open Recent` menu with the directories that were
        opened last."""
        self.recent_directories_menu.clear()
        directories = remove_missing_directories()
        if not directories:
            empty_action = self.recent_directories_menu.addAction(
                'No recent directories')
            empty_action.setEnabled(False)
            return
        for directory in directories:
            action = self.recent_directories_menu.addAction(
                f'{directory.name} — {directory.parent.name}')
            action.setToolTip(str(directory))
            action.triggered.connect(
                lambda _checked=False, path=directory:
                self.load_directory(path))
        self.recent_directories_menu.addSeparator()
        clear_action = self.recent_directories_menu.addAction('Clear List')
        clear_action.triggered.connect(self.clear_recent_directories_menu)

    @Slot()
    def clear_recent_directories_menu(self):
        """Empties the `Open Recent` menu."""
        clear_recent_directories()
        self.update_recent_directories_menu()

    @Slot()
    def reload_directory(self):
        # Save the filter text and the index of the selected image to restore
        # them after reloading the directory.
        filter_text = self.image_list.filter_line_edit.text()
        search_text = self.tag_search_text
        select_index_key = ('image_index'
                            if self.proxy_image_list_model.filter is None
                            else 'filtered_image_index')
        select_index = self.settings.value(select_index_key, type=int) or 0
        self.load_directory(self.directory_path)
        self.image_list.filter_line_edit.setText(filter_text)
        self.apply_image_list_filter()
        self.update_tag_highlighting(search_text)
        # If the selected image index is out of bounds due to images being
        # deleted, select the last image.
        if select_index >= self.proxy_image_list_model.rowCount():
            select_index = self.proxy_image_list_model.rowCount() - 1
        self.image_list.list_view.setCurrentIndex(
            self.proxy_image_list_model.index(select_index, 0))

    @Slot()
    def show_tag_search_dialog(self):
        """Ask for a text to search for within all tags."""
        search_text, is_accepted = QInputDialog.getText(
            self, 'Search in Tags',
            'Text to search for in all tags (it is added to the image '
            'filter):',
            QLineEdit.EchoMode.Normal, self.tag_search_text)
        if not is_accepted:
            return
        self.apply_tag_search(search_text)

    @Slot(str)
    def apply_tag_search(self, search_text: str):
        """
        Add the search text to the image filter as a clause that the user can
        modify and highlight it in all displayed tags.
        """
        self.update_tag_highlighting(search_text)
        self.image_list.filter_line_edit.set_search_clause(search_text)
        self.apply_image_list_filter()

    @Slot(str)
    def update_tag_highlighting(self, search_text: str):
        """Highlight the search text in all displayed tags."""
        self.tag_search_text = search_text
        self.image_list.set_highlight_text(search_text)
        self.image_tags_editor.set_highlight_text(search_text)
        self.all_tags_editor.set_highlight_text(search_text)

    @Slot(float)
    def zoom(self, factor: float):
        """Updates the zoom actions to reflect the current zoom."""
        if factor < 0:
            self.zoom_fit_best_action.setChecked(True)
            self.zoom_original_action.setChecked(False)
        elif factor == 1.0:
            self.zoom_fit_best_action.setChecked(False)
            self.zoom_original_action.setChecked(True)
        else:
            self.zoom_fit_best_action.setChecked(False)
            self.zoom_original_action.setChecked(False)

    @Slot()
    def show_settings_dialog(self):
        settings_dialog = SettingsDialog(parent=self)
        settings_dialog.exec()

    @Slot()
    def show_find_and_replace_dialog(self):
        find_and_replace_dialog = FindAndReplaceDialog(
            parent=self, image_list_model=self.image_list_model)
        find_and_replace_dialog.exec()

    @Slot()
    def show_batch_reorder_tags_dialog(self):
        batch_reorder_tags_dialog = BatchReorderTagsDialog(
            parent=self, image_list_model=self.image_list_model,
            tag_counter_model=self.tag_counter_model)
        batch_reorder_tags_dialog.exec()

    @Slot()
    def remove_duplicate_tags(self):
        removed_tag_count = self.image_list_model.remove_duplicate_tags()
        message_box = QMessageBox()
        message_box.setWindowTitle('Remove Duplicate Tags')
        message_box.setIcon(QMessageBox.Icon.Information)
        if not removed_tag_count:
            text = 'No duplicate tags were found.'
        else:
            text = (f'Removed {removed_tag_count} duplicate '
                    f'{pluralize("tag", removed_tag_count)}.')
        message_box.setText(text)
        message_box.exec()

    @Slot()
    def remove_empty_tags(self):
        removed_tag_count = self.image_list_model.remove_empty_tags()
        message_box = QMessageBox()
        message_box.setWindowTitle('Remove Empty Tags')
        message_box.setIcon(QMessageBox.Icon.Information)
        if not removed_tag_count:
            text = 'No empty tags were found.'
        else:
            text = (f'Removed {removed_tag_count} empty '
                    f'{pluralize("tag", removed_tag_count)}.')
        message_box.setText(text)
        message_box.exec()

    def create_menus(self):
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu('File')
        load_directory_action = QAction('Load Directory...', parent=self)
        load_directory_action.setShortcut(QKeySequence('Ctrl+L'))
        load_directory_action.triggered.connect(self.select_and_load_directory)
        file_menu.addAction(load_directory_action)
        self.recent_directories_menu = QMenu('Open Recent', parent=self)
        file_menu.addMenu(self.recent_directories_menu)
        self.update_recent_directories_menu()
        self.reload_directory_action.setShortcuts(
            [QKeySequence('Ctrl+Shift+L'), QKeySequence('F5')])
        self.reload_directory_action.triggered.connect(self.reload_directory)
        file_menu.addAction(self.reload_directory_action)
        settings_action = QAction('Settings...', parent=self)
        settings_action.setShortcut(QKeySequence('Ctrl+Alt+S'))
        settings_action.triggered.connect(self.show_settings_dialog)
        file_menu.addAction(settings_action)
        exit_action = QAction('Exit', parent=self)
        exit_action.setShortcut(QKeySequence('Ctrl+W'))
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        edit_menu = menu_bar.addMenu('Edit')
        self.undo_action.setShortcut(QKeySequence('Ctrl+Z'))
        self.undo_action.triggered.connect(self.image_list_model.undo)
        self.undo_action.setDisabled(True)
        edit_menu.addAction(self.undo_action)
        self.redo_action.setShortcut(QKeySequence('Ctrl+Y'))
        self.redo_action.triggered.connect(self.image_list_model.redo)
        self.redo_action.setDisabled(True)
        edit_menu.addAction(self.redo_action)
        search_tags_action = QAction('Search in Tags...', parent=self)
        search_tags_action.setShortcut(QKeySequence('Ctrl+F'))
        search_tags_action.triggered.connect(self.show_tag_search_dialog)
        edit_menu.addAction(search_tags_action)
        find_and_replace_action = QAction('Find and Replace...', parent=self)
        find_and_replace_action.setShortcut(QKeySequence('Ctrl+R'))
        find_and_replace_action.triggered.connect(
            self.show_find_and_replace_dialog)
        edit_menu.addAction(find_and_replace_action)
        batch_reorder_tags_action = QAction('Batch Reorder Tags...',
                                            parent=self)
        batch_reorder_tags_action.setShortcut(QKeySequence('Ctrl+B'))
        batch_reorder_tags_action.triggered.connect(
            self.show_batch_reorder_tags_dialog)
        edit_menu.addAction(batch_reorder_tags_action)
        remove_duplicate_tags_action = QAction('Remove Duplicate Tags',
                                               parent=self)
        remove_duplicate_tags_action.setShortcut(QKeySequence('Ctrl+D'))
        remove_duplicate_tags_action.triggered.connect(
            self.remove_duplicate_tags)
        edit_menu.addAction(remove_duplicate_tags_action)
        remove_empty_tags_action = QAction('Remove Empty Tags', parent=self)
        remove_empty_tags_action.setShortcut(QKeySequence('Ctrl+E'))
        remove_empty_tags_action.triggered.connect(
            self.remove_empty_tags)
        edit_menu.addAction(remove_empty_tags_action)

        view_menu = menu_bar.addMenu('View')
        self.toggle_toolbar_action.setCheckable(True)
        self.toggle_toolbar_action.setChecked(True)
        self.toggle_image_list_action.setCheckable(True)
        self.toggle_image_tags_editor_action.setCheckable(True)
        self.toggle_all_tags_editor_action.setCheckable(True)
        self.toggle_llm_tagger_action.setCheckable(True)
        self.toggle_utilities_action.setCheckable(True)
        self.toggle_toolbar_action.triggered.connect(
            lambda is_checked: self.toolbar.setVisible(is_checked))
        self.toggle_image_list_action.triggered.connect(
            lambda is_checked: self.image_list.setVisible(is_checked))
        self.toggle_image_tags_editor_action.triggered.connect(
            lambda is_checked: self.image_tags_editor.setVisible(is_checked))
        self.toggle_all_tags_editor_action.triggered.connect(
            lambda is_checked: self.all_tags_editor.setVisible(is_checked))
        self.toggle_llm_tagger_action.triggered.connect(
            lambda is_checked: self.llm_tagger.setVisible(is_checked))
        self.toggle_utilities_action.triggered.connect(
            lambda is_checked: self.utilities.setVisible(is_checked))
        view_menu.addAction(self.toggle_toolbar_action)
        view_menu.addAction(self.toggle_image_list_action)
        view_menu.addAction(self.toggle_image_tags_editor_action)
        view_menu.addAction(self.toggle_all_tags_editor_action)
        view_menu.addAction(self.toggle_llm_tagger_action)
        view_menu.addAction(self.toggle_utilities_action)

        help_menu = menu_bar.addMenu('Help')
        open_github_repository_action = QAction('GitHub', parent=self)
        open_github_repository_action.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl(GITHUB_REPOSITORY_URL)))
        help_menu.addAction(open_github_repository_action)

    @Slot()
    def update_undo_and_redo_actions(self):
        if self.image_list_model.undo_stack:
            undo_action_name = self.image_list_model.undo_stack[-1].action_name
            self.undo_action.setText(f'Undo "{undo_action_name}"')
            self.undo_action.setDisabled(False)
        else:
            self.undo_action.setText('Undo')
            self.undo_action.setDisabled(True)
        if self.image_list_model.redo_stack:
            redo_action_name = self.image_list_model.redo_stack[-1].action_name
            self.redo_action.setText(f'Redo "{redo_action_name}"')
            self.redo_action.setDisabled(False)
        else:
            self.redo_action.setText('Redo')
            self.redo_action.setDisabled(True)

    @Slot()
    def set_image_list_filter(self):
        """Schedules the filter to apply after the user pauses typing."""
        self.filter_timer.start()

    @Slot()
    def apply_image_list_filter(self):
        self.filter_timer.stop()
        filter_ = self.image_list.filter_line_edit.parse_filter_text()
        self.proxy_image_list_model.filter = filter_
        # Apply the new filter.
        self.proxy_image_list_model.invalidateFilter()
        if filter_ is None:
            all_tags_list = self.all_tags_editor.all_tags_list
            # Clearing the All Tags selection here must not count as the user
            # deselecting the last tag, which would clear the filter text the
            # user is typing (an unfinished filter is briefly invalid).
            all_tags_list.suppress_filter_on_selection_change = True
            try:
                all_tags_list.selectionModel().clearSelection()
                # Clear the current index.
                all_tags_list.setCurrentIndex(QModelIndex())
            finally:
                all_tags_list.suppress_filter_on_selection_change = False
            # Select the previously selected image in the unfiltered image
            # list.
            select_index = self.settings.value('image_index', type=int) or 0
            self.image_list.list_view.setCurrentIndex(
                self.proxy_image_list_model.index(select_index, 0))
        else:
            # Select the first image.
            self.image_list.list_view.setCurrentIndex(
                self.proxy_image_list_model.index(0, 0))

    @Slot()
    def clear_image_list_filter(self):
        """Clears the image list filter and the search highlighting."""
        self.image_list.filter_line_edit.clear()
        self.apply_image_list_filter()
        self.update_tag_highlighting('')

    @Slot()
    def save_image_index(self, proxy_image_index: QModelIndex):
        """Save the index of the currently selected image."""
        settings_key = ('image_index'
                        if self.proxy_image_list_model.filter is None
                        else 'filtered_image_index')
        self.settings.setValue(settings_key, proxy_image_index.row())

    @Slot()
    def schedule_image_info_update(self):
        """Updates the overlay after the current change is finished.

        The caption file is written to disk after the change is signalled,
        so the update is deferred to read the file after it was written.
        """
        self.image_info_timer.start()

    @Slot(list)
    def send_images_to_ai_tagger(self, image_indices: list[QModelIndex]):
        """Tag the selected images with the AI tagger.

        The scope of the tagger is set to the selected images, so that the
        run covers exactly the images that were selected.
        """
        self.llm_tagger.set_scope(TagScope.SELECTED)
        self.llm_tagger.raise_()
        self.llm_tagger.start_tagging_images(image_indices)

    def set_audit_log_enabled(self, enabled: bool):
        """Enables the audit log of the tagging runs.

        The `--logs` command line option turns it on.
        """
        self.llm_tagger.settings_form.audit_log_check_box.setChecked(enabled)

    @Slot()
    def schedule_utilities_refresh(self):
        """Updates the utilities panel after the current change."""
        self.utilities_timer.start()

    @Slot()
    def update_image_info_overlay(self):
        """Update the overlay on the large image.

        The overlay shows the dimensions of every selected image and, when
        the dataset is a git repository, the tags that were added and
        removed in the caption file of the image since the committed
        version.
        """
        selected_indices = self.image_list.get_selected_image_indices()
        current_index = self.image_list_selection_model.currentIndex()
        current_source_index = (self.proxy_image_list_model.mapToSource(
            current_index) if current_index.isValid() else None)
        entries = []
        for source_index in selected_indices:
            image: Image = self.image_list_model.data(
                source_index, Qt.ItemDataRole.UserRole)
            if image is None:
                continue
            entries.append(ImageInfo(
                name=image.path.name,
                dimensions=image.dimensions,
                is_current=(current_source_index is not None
                            and source_index == current_source_index)))
        hidden_count = 0
        if len(entries) > MAX_OVERLAY_IMAGES:
            hidden_count = len(entries) - MAX_OVERLAY_IMAGES
            entries = entries[:MAX_OVERLAY_IMAGES]
        caption_paths = []
        current_tags = {}
        for entry, source_index in zip(entries, selected_indices[:len(entries)]):
            image: Image = self.image_list_model.data(
                source_index, Qt.ItemDataRole.UserRole)
            if image is None:
                continue
            caption_path = get_caption_path(image.path)
            caption_paths.append(caption_path)
            current_tags[caption_path] = image.tags
        diffs = self.git_caption_state.get_diffs(caption_paths, current_tags,
                                                 force=True)
        for entry, caption_path in zip(entries, caption_paths):
            entry.diff = diffs.get(caption_path)
        self.image_viewer.set_overlay_info(entries, hidden_count)

    def connect_toolbar_signals(self):
        self.zoom_fit_best_action.triggered.connect(
            lambda: self.image_viewer.zoom_fit())
        self.zoom_in_action.triggered.connect(
            lambda: self.image_viewer.zoom_in())
        self.zoom_original_action.triggered.connect(
            lambda: self.image_viewer.zoom_original())
        self.zoom_out_action.triggered.connect(
            lambda: self.image_viewer.zoom_out())
        self.toolbar.visibilityChanged.connect(
            lambda: self.toggle_toolbar_action.setChecked(
                self.toolbar.isVisible()))

    def connect_image_list_signals(self):
        self.image_list.filter_line_edit.textChanged.connect(
            self.set_image_list_filter)
        self.image_list_selection_model.currentChanged.connect(
            self.save_image_index)
        self.image_list_selection_model.currentChanged.connect(
            self.image_list.update_image_index_label)
        self.image_list_selection_model.currentChanged.connect(
            self.image_viewer.load_image)
        self.image_list_selection_model.currentChanged.connect(
            self.image_tags_editor.load_image_tags)
        self.image_list_selection_model.currentChanged.connect(
            self.schedule_image_info_update)
        self.image_list_selection_model.selectionChanged.connect(
            self.schedule_image_info_update)
        self.image_list_model.modelReset.connect(
            lambda: self.tag_counter_model.count_tags(
                self.image_list_model.images))
        self.image_list_model.dataChanged.connect(
            lambda: self.tag_counter_model.count_tags(
                self.image_list_model.images))
        self.image_list_model.dataChanged.connect(
            self.image_tags_editor.reload_image_tags_if_changed)
        self.image_list_model.dataChanged.connect(
            self.schedule_image_info_update)
        self.image_list_model.dataChanged.connect(
            self.schedule_utilities_refresh)
        self.image_list_model.update_undo_and_redo_actions_requested.connect(
            self.update_undo_and_redo_actions)
        # Rows are inserted or removed from the proxy image list model when the
        # filter is changed.
        self.proxy_image_list_model.rowsInserted.connect(
            lambda: self.image_list.update_image_index_label(
                self.image_list.list_view.currentIndex()))
        self.proxy_image_list_model.rowsRemoved.connect(
            lambda: self.image_list.update_image_index_label(
                self.image_list.list_view.currentIndex()))
        self.image_list.list_view.directory_reload_requested.connect(
            self.reload_directory)
        self.image_list.list_view.tags_paste_requested.connect(
            self.image_list_model.add_tags)
        self.image_list.list_view.send_to_tagger_requested.connect(
            self.send_images_to_ai_tagger)
        # Connecting the signal directly without `isVisible()` causes the menu
        # item to be unchecked when the widget is an inactive tab.
        self.image_list.visibilityChanged.connect(
            lambda: self.toggle_image_list_action.setChecked(
                self.image_list.isVisible()))

    @Slot()
    def update_image_tags(self):
        image_index = self.image_tags_editor.image_index
        image: Image = self.image_list_model.data(image_index,
                                                  Qt.ItemDataRole.UserRole)
        old_tags = image.tags
        new_tags = self.image_tag_list_model.stringList()
        if old_tags == new_tags:
            return
        old_tags_count = len(old_tags)
        new_tags_count = len(new_tags)
        if new_tags_count > old_tags_count:
            self.image_list_model.add_to_undo_stack(
                action_name='Add Tag', should_ask_for_confirmation=False)
        elif new_tags_count == old_tags_count:
            if set(new_tags) == set(old_tags):
                self.image_list_model.add_to_undo_stack(
                    action_name='Reorder Tags',
                    should_ask_for_confirmation=False)
            else:
                self.image_list_model.add_to_undo_stack(
                    action_name='Rename Tag',
                    should_ask_for_confirmation=False)
        elif old_tags_count - new_tags_count == 1:
            self.image_list_model.add_to_undo_stack(
                action_name='Delete Tag', should_ask_for_confirmation=False)
        else:
            self.image_list_model.add_to_undo_stack(
                action_name='Delete Tags', should_ask_for_confirmation=False)
        self.image_list_model.update_image_tags(image_index, new_tags)

    def connect_image_tags_editor_signals(self):
        # `rowsInserted` does not have to be connected because `dataChanged`
        # is emitted when a tag is added.
        self.image_tag_list_model.modelReset.connect(self.update_image_tags)
        self.image_tag_list_model.dataChanged.connect(self.update_image_tags)
        self.image_tag_list_model.rowsMoved.connect(self.update_image_tags)
        self.image_tags_editor.visibilityChanged.connect(
            lambda: self.toggle_image_tags_editor_action.setChecked(
                self.image_tags_editor.isVisible()))
        self.image_tags_editor.tag_input_box.tags_addition_requested.connect(
            self.image_list_model.add_tags)

    @Slot()
    def set_image_list_filter_text(self, selected_tag: str):
        """
        Construct and set the image list filter text from the selected tag in
        the all tags list.
        """
        escaped_selected_tag = (selected_tag.replace('\\', '\\\\')
                                .replace('"', r'\"').replace("'", r"\'"))
        self.image_list.filter_line_edit.setText(
            f'tag:"{escaped_selected_tag}"')
        self.apply_image_list_filter()

    @Slot(str)
    def add_tag_to_selected_images(self, tag: str):
        selected_image_indices = self.image_list.get_selected_image_indices()
        self.image_list_model.add_tags([tag], selected_image_indices)
        self.image_tags_editor.select_last_tag()

    def connect_all_tags_editor_signals(self):
        self.all_tags_editor.clear_filter_button.clicked.connect(
            self.clear_image_list_filter)
        self.tag_counter_model.tags_renaming_requested.connect(
            self.image_list_model.rename_tags)
        self.tag_counter_model.tags_renaming_requested.connect(
            self.clear_image_list_filter)
        self.all_tags_editor.all_tags_list.image_list_filter_requested.connect(
            self.set_image_list_filter_text)
        self.all_tags_editor.all_tags_list.tag_addition_requested.connect(
            self.add_tag_to_selected_images)
        self.all_tags_editor.all_tags_list.tags_deletion_requested.connect(
            lambda tags, scope: self.image_list_model.delete_tags(
                tags, scope=scope, use_regex=False))
        self.all_tags_editor.all_tags_list.tags_deletion_requested.connect(
            self.clear_image_list_filter)
        self.all_tags_editor.all_tags_list.tag_rename_requested.connect(
            lambda old_tags, new_tag, scope: self.image_list_model.rename_tags(
                old_tags, new_tag, scope=scope, use_regex=False))
        self.all_tags_editor.visibilityChanged.connect(
            lambda: self.toggle_all_tags_editor_action.setChecked(
                self.all_tags_editor.isVisible()))

    def connect_llm_tagger_signals(self):
        self.llm_tagger.tags_generated.connect(
            lambda image_index, tags:
            self.image_list_model.update_image_tags(image_index, tags))
        self.llm_tagger.tags_generated.connect(
            lambda image_index, *_:
            self.image_tags_editor.reload_image_tags_if_changed(image_index,
                                                                image_index))
        self.llm_tagger.visibilityChanged.connect(
            lambda: self.toggle_llm_tagger_action.setChecked(
                self.llm_tagger.isVisible()))
        self.utilities.visibilityChanged.connect(
            lambda: self.toggle_utilities_action.setChecked(
                self.utilities.isVisible()))

    def restore(self):
        # Restore the window geometry and state.
        if self.settings.contains('geometry'):
            self.restoreGeometry(self.settings.value('geometry', type=bytes))
        else:
            self.showMaximized()
        self.restoreState(self.settings.value('window_state', type=bytes))
        # Get the last index of the last selected image.
        if self.settings.contains('image_index'):
            image_index = self.settings.value('image_index', type=int)
        else:
            image_index = 0
        # Load the last loaded directory.
        if self.settings.contains('directory_path'):
            directory_path = Path(self.settings.value('directory_path',
                                                      type=str))
            if directory_path.is_dir():
                self.load_directory(directory_path, select_index=image_index)
