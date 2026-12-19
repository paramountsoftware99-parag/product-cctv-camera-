from functools import lru_cache
from app.core.config import get_settings
from .base import StorageProvider


@lru_cache
def get_storage() -> StorageProvider:
    s = get_settings()
    if s.storage_provider == "s3":
        from .s3 import S3Storage
        return S3Storage(s.s3_bucket, s.s3_region)
    from .local import LocalStorage
    return LocalStorage(s.storage_dir)
