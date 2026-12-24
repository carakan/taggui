from enum import Enum


# `StrEnum` is a Python 3.11 feature that can be used here.
class AllTagsSortBy(str, Enum):
    FREQUENCY = 'Frequency'
    NAME = 'Name'
    LENGTH = 'Length'


class SortOrder(str, Enum):
    ASCENDING = 'Ascending'
    DESCENDING = 'Descending'


class ImageListSortBy(str, Enum):
    PATH = 'Path'
    NAME = 'Name'
    MODIFIED_TIME = 'Modified time'
    CREATED_TIME = 'Created time'
    FILE_SIZE = 'File size'
    RESOLUTION = 'Image resolution'
    TAG_COUNT = 'Tag count'
    TOKEN_COUNT = 'Token count'
