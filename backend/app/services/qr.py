import io
import secrets

import qrcode

PREFIX = "SSQR"


def new_payload(sku: str) -> str:
    # Opaque, unguessable, includes SKU for human readability on printed labels.
    return f"{PREFIX}:{sku}:{secrets.token_hex(6)}"


def render_png(payload: str, label: str | None = None) -> bytes:
    from PIL import Image, ImageDraw
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=3)
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    if label:
        w, h = img.size
        canvas = Image.new("RGB", (w, h + 40), "white")
        canvas.paste(img, (0, 0))
        d = ImageDraw.Draw(canvas)
        d.text((w // 2, h + 12), label[:40], fill="black", anchor="ma")
        img = canvas
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
