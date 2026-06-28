"""UTF-8 stream decoding helpers for subprocess/PTY output."""

from __future__ import annotations

import codecs


class Utf8StreamDecoder:
    """Decode UTF-8 incrementally so multibyte chars are not split across reads."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")

    def decode(self, data: bytes, *, final: bool = False) -> str:
        return self._decoder.decode(data, final=final)
