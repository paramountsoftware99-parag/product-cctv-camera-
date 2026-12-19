from abc import ABC, abstractmethod


class StorageProvider(ABC):
    """Replaceable file storage. Keys are tenant-prefixed relative paths."""
    key: str = "base"

    @abstractmethod
    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...
    @abstractmethod
    def get(self, key: str) -> bytes: ...
    @abstractmethod
    def delete(self, key: str) -> None: ...
    @abstractmethod
    def exists(self, key: str) -> bool: ...
