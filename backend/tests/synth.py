"""Synthetic but realistic test imagery: each 'product' is a unique printed package design
(shapes, stripes, text). Test views are rotated, scaled, perspective-warped, re-lit copies
placed on cluttered backgrounds - the AI must generalise, not memorise pixels."""
import cv2
import numpy as np


def product_design(seed: int, size=(420, 300)) -> np.ndarray:
    rng = np.random.default_rng(seed)
    w, h = size
    base = rng.integers(60, 230, 3).tolist()
    img = np.full((h, w, 3), base, np.uint8)
    for _ in range(14):
        c = rng.integers(0, 255, 3).tolist()
        kind = rng.integers(0, 3)
        if kind == 0:
            cv2.circle(img, (int(rng.integers(0, w)), int(rng.integers(0, h))), int(rng.integers(10, 60)), c, -1)
        elif kind == 1:
            x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
            cv2.rectangle(img, (x, y), (x + int(rng.integers(20, 120)), y + int(rng.integers(10, 80))), c, -1)
        else:
            pts = rng.integers(0, [w, h], (int(rng.integers(3, 6)), 2)).astype(np.int32)
            cv2.fillPoly(img, [pts], c)
    for i in range(3):
        txt = "".join(chr(int(c)) for c in rng.integers(65, 90, 6))
        cv2.putText(img, txt, (10 + 20 * i, 60 + 80 * i), cv2.FONT_HERSHEY_DUPLEX, 1.4, (0, 0, 0), 3)
        cv2.putText(img, txt, (10 + 20 * i, 60 + 80 * i), cv2.FONT_HERSHEY_DUPLEX, 1.4, (255, 255, 255), 1)
    return img


def background(seed: int, size=(800, 600)) -> np.ndarray:
    rng = np.random.default_rng(10_000 + seed)
    w, h = size
    bg = np.full((h, w, 3), rng.integers(90, 160, 3).tolist(), np.uint8)
    noise = rng.normal(0, 12, (h, w, 3))
    bg = np.clip(bg + noise, 0, 255).astype(np.uint8)
    for _ in range(6):
        cv2.line(bg, tuple(int(v) for v in rng.integers(0, [w, h])), tuple(int(v) for v in rng.integers(0, [w, h])),
                 rng.integers(0, 255, 3).tolist(), int(rng.integers(1, 4)))
    return bg


def view(design: np.ndarray, seed: int, angle=None, scale=None, bg_size=(800, 600), at=None, bg_seed=None, gain=None) -> tuple[np.ndarray, tuple]:
    rng = np.random.default_rng(seed)
    h, w = design.shape[:2]
    angle = rng.uniform(-25, 25) if angle is None else angle
    scale = rng.uniform(0.7, 1.1) if scale is None else scale
    jitter = rng.uniform(-0.06, 0.06, (4, 2)) * [w, h]
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = (src + jitter).astype(np.float32)
    P = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(design, P, (w, h), borderValue=(0, 0, 0))
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
    cos, sin = abs(M[0, 0]), abs(M[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    M[0, 2] += nw / 2 - w / 2
    M[1, 2] += nh / 2 - h / 2
    obj = cv2.warpAffine(warped, M, (nw, nh), borderValue=(0, 0, 0))
    mask = cv2.warpAffine(cv2.warpPerspective(np.full((h, w), 255, np.uint8), P, (w, h)), M, (nw, nh))
    bg = background(seed if bg_seed is None else bg_seed, bg_size)
    bw, bh = bg_size
    nw, nh = min(nw, bw), min(nh, bh)
    obj, mask = obj[:nh, :nw], mask[:nh, :nw]
    if at is None:
        x, y = int(rng.integers(0, bw - nw + 1)), int(rng.integers(0, bh - nh + 1))
    else:
        x, y = at
        x, y = max(0, min(bw - nw, x)), max(0, min(bh - nh, y))
    roi = bg[y:y + nh, x:x + nw]
    roi[mask > 0] = obj[mask > 0]
    gain = rng.uniform(0.8, 1.2) if gain is None else gain
    out = np.clip(bg.astype(np.float32) * gain, 0, 255).astype(np.uint8)
    return out, (x, y, x + nw, y + nh)


def jpeg(img) -> bytes:
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
