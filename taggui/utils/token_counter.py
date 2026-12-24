"""Token counting for captions, using the CLIP tokenizer.

The tokenizer is loaded with the `tokenizers` library directly, so no
machine-learning framework is needed to count tokens.
"""

from pathlib import Path

from tokenizers import Tokenizer

from utils.utils import get_resource_path

TOKENIZER_DIRECTORY_PATH = Path('clip-vit-base-patch32')
TOKENIZER_FILE_NAME = 'tokenizer.json'
# The `<|startoftext|>` and `<|endoftext|>` tokens are added by the
# tokenizer and are not part of the caption.
SPECIAL_TOKEN_COUNT = 2
MAX_CACHED_CAPTIONS = 200_000
BATCH_SIZE = 1000


class TokenCounter:
    """Counts the tokens of a caption.

    Tokenizing is slow, and the count only depends on the text, so the counts
    are cached by text. The cache is never stale because a text always has
    the same token count.
    """

    def __init__(self, tokenizer_directory_path: Path = TOKENIZER_DIRECTORY_PATH):
        tokenizer_path = (get_resource_path(tokenizer_directory_path)
                          / TOKENIZER_FILE_NAME)
        self.tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self.token_counts: dict[str, int] = {}

    def count_tokens(self, text: str) -> int:
        """The number of tokens of the text, without the special tokens."""
        token_count = self.token_counts.get(text)
        if token_count is None:
            token_count = (len(self.tokenizer.encode(text).ids)
                           - SPECIAL_TOKEN_COUNT)
            self._store(text, token_count)
        return token_count

    def cache_token_counts(self, texts):
        """Count the uncached texts in batches, which is faster than one by
        one."""
        missing_texts = list(dict.fromkeys(
            text for text in texts if text not in self.token_counts))
        for start in range(0, len(missing_texts), BATCH_SIZE):
            batch = missing_texts[start:start + BATCH_SIZE]
            encodings = self.tokenizer.encode_batch(batch)
            for text, encoding in zip(batch, encodings):
                self._store(text, len(encoding.ids) - SPECIAL_TOKEN_COUNT)

    def _store(self, text: str, token_count: int):
        if len(self.token_counts) >= MAX_CACHED_CAPTIONS:
            self.token_counts.clear()
        self.token_counts[text] = token_count
