from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QGridLayout, QLabel,
                               QLineEdit, QPushButton, QVBoxLayout)

from models.image_list_model import Scope
from utils.utils import list_with_and, pluralize


class RenameTagDialog(QDialog):
    """Asks for the new name of a tag, and the images it is renamed in."""

    def __init__(self, parent, old_tags, scope_options=None):
        super().__init__(parent)
        self.old_tags = list(old_tags)
        self.scope_options = [s.value if isinstance(s, Scope) else str(s)
                              for s in (scope_options or list(Scope))]
        self.setWindowTitle('Edit Tag')
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)

        if len(self.old_tags) < 10:
            quoted = [f'"{tag}"' for tag in self.old_tags]
            description = (f'Rename {len(quoted)} '
                           f'{pluralize("tag", len(quoted))} '
                           f'{list_with_and(quoted)}')
        else:
            description = f'Rename {len(self.old_tags)} tags'
        description += ' to:'

        description_label = QLabel(description)
        description_label.setWordWrap(True)
        layout.addWidget(description_label)

        grid_layout = QGridLayout()
        grid_layout.setHorizontalSpacing(20)
        grid_layout.setVerticalSpacing(12)
        grid_layout.addWidget(QLabel('New name'), 0, 0,
                              Qt.AlignmentFlag.AlignRight)
        self.new_name_line_edit = QLineEdit()
        self.new_name_line_edit.setClearButtonEnabled(True)
        grid_layout.addWidget(self.new_name_line_edit, 0, 1)
        grid_layout.addWidget(QLabel('Scope'), 1, 0,
                              Qt.AlignmentFlag.AlignRight)
        self.scope_combo_box = QComboBox()
        self.scope_combo_box.addItems(self.scope_options)
        self.scope_combo_box.currentTextChanged.connect(self.update_button)
        grid_layout.addWidget(self.scope_combo_box, 1, 1)
        layout.addLayout(grid_layout)

        self.rename_button = QPushButton('Rename')
        self.rename_button.clicked.connect(self.accept)
        layout.addWidget(self.rename_button)

        self.new_name_line_edit.textChanged.connect(self.update_button)
        self.update_button()

    def update_button(self):
        """Enable or disable the rename button."""
        self.rename_button.setEnabled(bool(self.new_name_line_edit.text()))

    def get_new_name(self) -> str:
        return self.new_name_line_edit.text()

    def get_scope(self) -> str:
        return self.scope_combo_box.currentText()
