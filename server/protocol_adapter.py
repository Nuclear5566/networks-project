from typing import Protocol

from .models import Message


class ProtocolCodec(Protocol):
    name: str            # "json", "binary"
    is_binary: bool

    def decode(self, data: str | bytes) -> Message:
        """Raise BadMessage if the data is invalid. sender_id may be left empty."""

    def encode(self, message: Message) -> str | bytes:
        """Return str for text-frame protocols, bytes for binary ones."""


_CODECS: dict[str, ProtocolCodec] = {}


def register_codec(codec: ProtocolCodec) -> None:
    _CODECS[codec.name] = codec


def get_codec(name: str) -> ProtocolCodec | None:
    return _CODECS.get(name)