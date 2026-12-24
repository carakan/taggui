from enum import Enum

from PySide6.QtCore import (QItemSelection, QItemSelectionModel, Qt, Signal,
                            Slot)
from PySide6.QtGui import QContextMenuEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDialog,
                               QDockWidget, QHBoxLayout, QLabel, QLineEdit,
                               QListView, QMenu, QMessageBox, QVBoxLayout,
                               QWidget)

from dialogs.rename_tag_dialog import RenameTagDialog
from models.image_list_model import Scope
from models.proxy_tag_counter_model import ProxyTagCounterModel
from models.tag_counter_model import TagCounterModel
from utils.big_widgets import TallPushButton
from utils.enums import AllTagsSortBy, SortOrder
from utils.right_click_mixin import RightClickKeepsCurrentMixin
from utils.settings_widgets import SettingsComboBox
from utils.text_edit_item_delegate import TextEditItemDelegate
from utils.utils import get_confirmation_dialog_reply, list_with_and, pluralize


class FilterLineEdit(QLineEdit):
    def __init__(self):
        super().__init__()
        self.setPlaceholderText('Search Tags')
        self.setStyleSheet('padding: 8px;')
        self.setClearButtonEnabled(True)


class ClickAction(str, Enum):
    FILTER_IMAGES = 'Filter images for tag'
    ADD_TO_SELECTED = 'Add tag to selected images'


class AllTagsList(RightClickKeepsCurrentMixin, QListView):
    image_list_filter_requested = Signal(str)
    tag_addition_requested = Signal(str)
    tags_deletion_requested = Signal(list, str)
    tag_rename_requested = Signal(list, str, str)

    def __init__(self, proxy_tag_counter_model: ProxyTagCounterModel,
                 all_tags_editor: 'AllTagsEditor'):
        super().__init__()
        self.setModel(proxy_tag_counter_model)
        self.all_tags_editor = all_tags_editor
        self.delegate = TextEditItemDelegate(self)
        self.setItemDelegate(self.delegate)
        self.setWordWrap(True)
        # Set while the app itself clears the selection, so that it does not
        # count as the user deselecting the last tag.
        self.suppress_filter_on_selection_change = False
        # `selectionChanged` must be used and not `currentChanged` because
        # `currentChanged` is not emitted when the same tag is deselected and
        # selected again.
        self.selectionModel().selectionChanged.connect(
            self.handle_selection_change)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            click_action = (self.all_tags_editor.click_action_combo_box
                            .currentText())
            if click_action == ClickAction.ADD_TO_SELECTED:
                index = self.indexAt(event.pos())
                tag = index.data(Qt.ItemDataRole.EditRole)
                self.tag_addition_requested.emit(tag)
        super().mousePressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent):
        index = self.indexAt(event.pos())
        if not index.isValid():
            return
        if not self.selectionModel().isSelected(index):
            self.setCurrentIndex(index)
            self.selectionModel().select(
                index, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.show_tag_menu(event.globalPos())

    def get_selected_tags(self):
        tags = []
        for selected_index in self.selectedIndexes():
            tag, _ = selected_index.data(Qt.ItemDataRole.UserRole)
            tags.append(tag)
        return tags

    def get_selected_tags_and_count(self):
        tags = []
        tags_count = 0
        for selected_index in self.selectedIndexes():
            tag, tag_count = selected_index.data(Qt.ItemDataRole.UserRole)
            tags.append(tag)
            tags_count += tag_count
        return tags, tags_count

    def create_tag_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction('Copy Tag to Clipboard', self.copy_selected_tags)
        menu.addAction(
            'Delete Tag from Selected Images',
            lambda: self.delete_selected_tags(Scope.SELECTED_IMAGES))
        menu.addAction('Delete Tag Globally',
                       lambda: self.delete_selected_tags(Scope.ALL_IMAGES))
        menu.addAction('Edit Tag Name...', self.edit_selected_tags)
        return menu

    def show_tag_menu(self, global_pos):
        self.create_tag_menu().exec(global_pos)

    def copy_selected_tags(self):
        tags = self.get_selected_tags()
        QApplication.clipboard().setText('\n'.join(tags))

    def delete_selected_tags(self, scope: Scope | str = Scope.ALL_IMAGES):
        tags, tags_count = self.get_selected_tags_and_count()
        if not tags:
            return
        question = (f'Delete {tags_count} {pluralize("instance", tags_count)} '
                    f'of ')
        if len(tags) < 10:
            quoted_tags = [f'"{tag}"' for tag in tags]
            question += (f'{pluralize("tag", len(tags))} '
                         f'{list_with_and(quoted_tags)}')
        else:
            question += f'{len(tags)} tags'
        question += f' in {str(scope).lower()}?'
        reply = get_confirmation_dialog_reply(
            title=f'Delete {pluralize("Tag", len(tags))}', question=question)
        if reply == QMessageBox.StandardButton.Yes:
            self.tags_deletion_requested.emit(tags, scope)

    def edit_selected_tags(self):
        old_tags = self.get_selected_tags()
        if not old_tags:
            return
        dialog = RenameTagDialog(self, old_tags,
                                 scope_options=[Scope.ALL_IMAGES,
                                                Scope.FILTERED_IMAGES,
                                                Scope.SELECTED_IMAGES])
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_tag = dialog.get_new_name()
        scope = dialog.get_scope()
        if not new_tag:
            return
        self.tag_rename_requested.emit(old_tags, new_tag, scope)

    def set_highlight_text(self, text: str | None):
        """Set the text that is highlighted in the displayed tags."""
        self.delegate.highlight_text = text
        self.viewport().update()

    def keyPressEvent(self, event: QKeyEvent):
        """
        Delete all instances of the selected tag when the delete key or
        backspace key is pressed.
        """
        if event.key() not in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            super().keyPressEvent(event)
            return
        self.delete_selected_tags(Scope.ALL_IMAGES)

    def handle_selection_change(self, selected: QItemSelection, _):
        if self.suppress_filter_on_selection_change:
            return
        click_action = (self.all_tags_editor.click_action_combo_box
                        .currentText())
        if click_action != ClickAction.FILTER_IMAGES:
            return
        if not selected.indexes():
            return
        selected_tag = selected.indexes()[0].data(Qt.ItemDataRole.EditRole)
        self.image_list_filter_requested.emit(selected_tag)


class AllTagsEditor(QDockWidget):
    def __init__(self, tag_counter_model: TagCounterModel):
        super().__init__()
        self.tag_counter_model = tag_counter_model

        # Each `QDockWidget` needs a unique object name for saving its state.
        self.setObjectName('all_tags_editor')
        self.setWindowTitle('All Tags')
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        self.proxy_tag_counter_model = ProxyTagCounterModel(
            self.tag_counter_model)
        self.proxy_tag_counter_model.setFilterRole(Qt.ItemDataRole.EditRole)
        self.filter_line_edit = FilterLineEdit()
        click_action_layout = QHBoxLayout()
        click_action_label = QLabel('Tag click action')
        self.click_action_combo_box = SettingsComboBox(
            key='all_tags_click_action')
        self.click_action_combo_box.addItems(list(ClickAction))
        click_action_layout.addWidget(click_action_label)
        click_action_layout.addWidget(self.click_action_combo_box, stretch=1)
        sort_layout = QHBoxLayout()
        sort_label = QLabel('Sort by')
        self.sort_by_combo_box = SettingsComboBox(key='all_tags_sort_by',
                                                  default='Frequency')
        self.sort_by_combo_box.addItems(list(AllTagsSortBy))
        self.sort_by_combo_box.currentTextChanged.connect(self.sort_tags)
        self.sort_order_combo_box = SettingsComboBox(key='all_tags_sort_order',
                                                     default='Descending')
        self.sort_order_combo_box.addItems(list(SortOrder))
        self.sort_order_combo_box.currentTextChanged.connect(self.sort_tags)
        sort_layout.addWidget(sort_label)
        sort_layout.addWidget(self.sort_by_combo_box, stretch=1)
        sort_layout.addWidget(self.sort_order_combo_box, stretch=1)
        self.clear_filter_button = TallPushButton('Clear Image List Filter')
        self.clear_filter_button.setFixedHeight(
            int(self.clear_filter_button.sizeHint().height() * 1.5))
        self.all_tags_list = AllTagsList(self.proxy_tag_counter_model,
                                         all_tags_editor=self)
        self.tag_count_label = QLabel()
        # A container widget is required to use a layout with a `QDockWidget`.
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.addWidget(self.filter_line_edit)
        layout.addLayout(click_action_layout)
        layout.addLayout(sort_layout)
        layout.addWidget(self.clear_filter_button)
        layout.addWidget(self.all_tags_list)
        layout.addWidget(self.tag_count_label)
        self.setWidget(container)

        self.proxy_tag_counter_model.modelReset.connect(
            self.update_tag_count_label)
        self.proxy_tag_counter_model.rowsInserted.connect(
            self.update_tag_count_label)
        self.proxy_tag_counter_model.rowsRemoved.connect(
            self.update_tag_count_label)
        self.filter_line_edit.textChanged.connect(self.set_filter)
        self.filter_line_edit.textChanged.connect(self.update_tag_count_label)
        self.click_action_combo_box.currentTextChanged.connect(
            self.set_selection_mode)
        self.set_selection_mode(self.click_action_combo_box.currentText())
        self.sort_tags()

    def set_highlight_text(self, text: str | None):
        """Set the text that is highlighted in the displayed tags."""
        self.all_tags_list.set_highlight_text(text)

    @Slot()
    def sort_tags(self):
        self.proxy_tag_counter_model.sort_by = (self.sort_by_combo_box
                                                .currentText())
        if self.sort_order_combo_box.currentText() == SortOrder.ASCENDING:
            sort_order = Qt.SortOrder.AscendingOrder
        else:
            sort_order = Qt.SortOrder.DescendingOrder
        # `invalidate()` must be called to force the proxy model to re-sort.
        self.proxy_tag_counter_model.invalidate()
        self.proxy_tag_counter_model.sort(0, sort_order)

    @Slot(str)
    def set_filter(self, filter_):
        # Replace escaped wildcard characters to make them compatible with
        # the `fnmatch` module.
        filter_ = filter_.replace(r'\?', '[?]').replace(r'\*', '[*]')
        self.proxy_tag_counter_model.filter = filter_
        # `invalidate()` must be called to force the proxy model to re-filter.
        self.proxy_tag_counter_model.invalidate()

    @Slot()
    def update_tag_count_label(self):
        total_tag_count = self.tag_counter_model.rowCount()
        filtered_tag_count = self.proxy_tag_counter_model.rowCount()
        self.tag_count_label.setText(f'{filtered_tag_count} / '
                                     f'{total_tag_count} Tags')

    @Slot(str)
    def set_selection_mode(self, click_action: str):
        if click_action == ClickAction.FILTER_IMAGES:
            self.all_tags_list.setSelectionMode(
                QAbstractItemView.SelectionMode.ExtendedSelection)
        elif click_action == ClickAction.ADD_TO_SELECTED:
            self.all_tags_list.setSelectionMode(
                QAbstractItemView.SelectionMode.SingleSelection)
            self.all_tags_list.selectionModel().select(
                self.all_tags_list.selectionModel().currentIndex(),
                QItemSelectionModel.SelectionFlag.ClearAndSelect)
