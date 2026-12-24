import operator
from fnmatch import fnmatchcase

from PySide6.QtCore import QModelIndex, QSortFilterProxyModel, Qt

from models.image_list_model import ImageListModel
from utils.image import Image
from utils.token_counter import TokenCounter

COMPARISON_OPERATORS = {
    '=': operator.eq,
    '==': operator.eq,
    '!=': operator.ne,
    '<': operator.lt,
    '>': operator.gt,
    '<=': operator.le,
    '>=': operator.ge
}
WILDCARD_CHARACTERS = frozenset('*?[')


class _ImageFilterValues:
    """The values of one image that filter terms are matched against, each
    built at most once however many terms the filter has."""

    def __init__(self, image: Image, tag_separator: str):
        self.image = image
        self.tag_separator = tag_separator
        self._caption = None
        self._casefolded_caption = None
        self._tag_set = None

    @property
    def caption(self) -> str:
        if self._caption is None:
            self._caption = self.tag_separator.join(self.image.tags)
        return self._caption

    @property
    def casefolded_caption(self) -> str:
        if self._casefolded_caption is None:
            self._casefolded_caption = self.caption.casefold()
        return self._casefolded_caption

    @property
    def tag_set(self) -> set[str]:
        if self._tag_set is None:
            self._tag_set = set(self.image.tags)
        return self._tag_set


def filter_uses_key(filter_: list | str | None, key: str) -> bool:
    """Whether the parsed filter contains a `key:` term."""
    if not isinstance(filter_, list):
        return False
    if filter_ and filter_[0] == key:
        return True
    return any(filter_uses_key(element, key) for element in filter_)


class ProxyImageListModel(QSortFilterProxyModel):
    def __init__(self, image_list_model: ImageListModel,
                 tokenizer: TokenCounter, tag_separator: str):
        super().__init__()
        self.tokenizer = tokenizer
        self.tag_separator = tag_separator
        self.filter: list | None = None
        # Connected before `setSourceModel` so they run before the proxy
        # re-filters the changed rows.
        image_list_model.dataChanged.connect(self._cache_changed_token_counts)
        image_list_model.modelReset.connect(self._cache_all_token_counts)
        self.setSourceModel(image_list_model)

    def invalidateFilter(self):
        self._cache_all_token_counts()
        super().invalidateFilter()

    def _cache_token_counts(self, images):
        if self.tokenizer is None or not filter_uses_key(self.filter,
                                                         'tokens'):
            return
        self.tokenizer.cache_token_counts(
            self.tag_separator.join(image.tags) for image in images)

    def _cache_all_token_counts(self):
        source_model = self.sourceModel()
        if source_model is not None:
            self._cache_token_counts(source_model.images)

    def _cache_changed_token_counts(self, top_left: QModelIndex,
                                    bottom_right: QModelIndex, *_):
        source_model = self.sourceModel()
        if source_model is None:
            return
        images = source_model.images
        self._cache_token_counts(
            images[max(top_left.row(), 0):bottom_right.row() + 1])

    def does_image_match_filter(self, image: Image,
                                filter_: list | str) -> bool:
        return self._matches(_ImageFilterValues(image, self.tag_separator),
                             filter_)

    def _matches(self, values: _ImageFilterValues,
                 filter_: list | str) -> bool:
        image = values.image
        if isinstance(filter_, str):
            return (fnmatchcase(values.caption, f'*{filter_}*')
                    or fnmatchcase(str(image.path), f'*{filter_}*'))
        if len(filter_) == 1:
            return self._matches(values, filter_[0])
        if len(filter_) == 2:
            if filter_[0] == 'NOT':
                return not self._matches(values, filter_[1])
            if filter_[0] == 'tag':
                tag_filter = filter_[1]
                if WILDCARD_CHARACTERS.isdisjoint(tag_filter):
                    return tag_filter in values.tag_set
                return any(fnmatchcase(tag, tag_filter)
                           for tag in image.tags)
            if filter_[0] == 'caption':
                return fnmatchcase(values.caption, f'*{filter_[1]}*')
            if filter_[0] == 'search':
                # A case-insensitive text search within all tags that is
                # appended to the image list filter with an AND.
                return filter_[1].casefold() in values.casefolded_caption
            if filter_[0] == 'name':
                return fnmatchcase(image.path.name, f'*{filter_[1]}*')
            if filter_[0] == 'path':
                return fnmatchcase(str(image.path), f'*{filter_[1]}*')
        if filter_[1] == 'AND':
            if len(filter_) < 3:
                return self._matches(values, filter_[0])
            return (self._matches(values, filter_[0])
                    and self._matches(values, filter_[2:]))
        if filter_[1] == 'OR':
            if len(filter_) < 3:
                return self._matches(values, filter_[0])
            return (self._matches(values, filter_[0])
                    or self._matches(values, filter_[2:]))
        comparison_operator = COMPARISON_OPERATORS[filter_[1]]
        number_to_compare = None
        if filter_[0] == 'tags':
            number_to_compare = len(image.tags)
        elif filter_[0] == 'chars':
            number_to_compare = len(values.caption)
        elif filter_[0] == 'tokens':
            if self.tokenizer is None:
                return True
            number_to_compare = self.tokenizer.count_tokens(values.caption)
        return comparison_operator(number_to_compare, int(filter_[2]))

    def filterAcceptsRow(self, source_row: int,
                         source_parent: QModelIndex) -> bool:
        # Show all images if there is no filter.
        if self.filter is None:
            return True
        image_index = self.sourceModel().index(source_row, 0)
        image: Image = self.sourceModel().data(image_index,
                                               Qt.ItemDataRole.UserRole)
        return self.does_image_match_filter(image, self.filter)

    def is_image_in_filtered_images(self, image: Image) -> bool:
        return (self.filter is None
                or self.does_image_match_filter(image, self.filter))
