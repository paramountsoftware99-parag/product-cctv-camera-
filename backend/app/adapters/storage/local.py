import os
from pathlib import Path
from .base import StorageProvider


class LocalStorage(StorageProvider):
    key = "local"

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("Invalid storage key")
        return p

    def put(self, key, data, content_type="application/octet-stream"):
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def get(self, key):
        return self._path(key).read_bytes()

    def delete(self, key):
        p = self._path(key)
        if p.exists():
            p.unlink()

    def exists(self, key):
        return self._path(key).exists()
