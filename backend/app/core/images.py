"""Secure image handling: validate by decoding (not by extension), strip metadata, compress, thumbnail."""
import hashlib
import io
import uuid

from PIL import Image, UnidentifiedImageError

from app.core.config import get_settings
from app.adapters.storage.factory import get_storage

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "BMP"}
Image.MAX_IMAGE_PIXELS = 40_000_000


class ImageValidationError(ValueError):
    pass


def process_image(data: bytes, max_side: int = 1600) -> tuple[bytes, bytes, str, int, int]:
    """Returns (jpeg_bytes, thumb_bytes, sha256_of_original, width, height)."""
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise ImageValidationError(f"File is larger than {get_settings().max_upload_mb} MB")
    try:
        img = Image.open(io.BytesIO(data))
        fmt = img.format
        img.verify()
        img = Image.open(io.BytesIO(data))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ImageValidationError("File is not a valid image")
    if fmt not in ALLOWED_FORMATS:
        raise ImageValidationError(f"Unsupported image format {fmt}. Use JPG, PNG, WEBP or BMP")
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88, optimize=True)  # re-encode: strips EXIF/embedded payloads
    th = img.copy()
    th.thumbnail((360, 360))
    tout = io.BytesIO()
    th.save(tout, "JPEG", quality=80)
    return out.getvalue(), tout.getvalue(), hashlib.sha256(data).hexdigest(), img.width, img.height


def store_image(tenant_id, folder: str, data: bytes) -> dict:
    jpeg, thumb, digest, w, h = process_image(data)
    name = uuid.uuid4().hex
    key = f"{tenant_id}/{folder}/{name}.jpg"
    tkey = f"{tenant_id}/{folder}/{name}_t.jpg"
    st = get_storage()
    st.put(key, jpeg, "image/jpeg")
    st.put(tkey, thumb, "image/jpeg")
    return {"storage_key": key, "thumb_key": tkey, "content_hash": digest, "width": w, "height": h}


def store_raw_jpeg(tenant_id, folder: str, jpeg: bytes) -> str:
    key = f"{tenant_id}/{folder}/{uuid.uuid4().hex}.jpg"
    get_storage().put(key, jpeg, "image/jpeg")
    return key
