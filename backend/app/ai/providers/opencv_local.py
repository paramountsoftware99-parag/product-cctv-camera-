"""Classical computer-vision provider (OpenCV). Runs fully offline, no downloads.

Identification: ORB keypoint descriptors + RANSAC homography verification + HSV colour
histogram similarity against every reference image of every trained product.
Detection: motion/foreground segmentation (MOG2) for video streams; whole frame for stills.
Best for: flat/textured items (boxes, tiles, packaged goods, labels). Weak for plain,
texture-less or highly reflective items: use the YOLO provider or a cloud provider for those."""
from __future__ import annotations

import io

import cv2
import numpy as np

from app.ai.base import AIProvider, Capabilities, Detection, Match, TrainResult, TrainingImage

MAX_SIDE = 640


def _prep(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    s = MAX_SIDE / max(h, w)
    if s < 1:
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return img


class OpenCVLocalProvider(AIProvider):
    key = "opencv_local"
    name = "OpenCV Local (ORB + colour)"

    def initialize(self) -> None:
        self.orb = cv2.ORB_create(nfeatures=int(self.config.get("orb_features", 1000)))
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING)

    @classmethod
    def capabilities(cls):
        return Capabilities(detect_objects=True, identify_product=True, custom_training="local_index",
                            runs_offline=True, needs_credentials=False,
                            notes="Feature-index training (seconds). Motion-based detection on video.")

    @classmethod
    def config_schema(cls):
        return [
            {"name": "orb_features", "type": "number", "default": 1000, "label": "Keypoints per image"},
            {"name": "min_inliers", "type": "number", "default": 12, "label": "Minimum geometric inliers"},
            {"name": "min_object_area", "type": "number", "default": 0.01, "label": "Min object area (fraction of frame)"},
        ]

    # ------------------------------------------------------------- features
    def _features(self, img: np.ndarray):
        img = _prep(img)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)
        kps, desc = self.orb.detectAndCompute(gray, None)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [30, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        pts = np.array([k.pt for k in kps], dtype=np.float32) if kps else np.zeros((0, 2), np.float32)
        if desc is None:
            desc = np.zeros((0, 32), np.uint8)
        return pts, desc, hist.flatten().astype(np.float32)

    # ------------------------------------------------------------- training
    def train_model(self, images: list[TrainingImage]) -> TrainResult:
        self.initialize()
        feats = []
        for ti in images:
            pts, desc, hist = self._features(ti.image)
            feats.append((ti.product_id, ti.image_id, pts, desc, hist))
        index = self._pack(feats)
        self._index = self._unpack(index)
        # Leave-one-out accuracy on reference images (only products with >=2 images are measurable)
        correct = total = 0
        by_product: dict[str, int] = {}
        for f in feats:
            by_product[f[0]] = by_product.get(f[0], 0) + 1
        for i, (pid, _iid, pts, desc, hist) in enumerate(feats):
            if by_product[pid] < 2:
                continue
            m = self._match((pts, desc, hist), exclude=i)
            total += 1
            correct += int(m.product_id == pid)
        metrics = {
            "reference_images": len(feats),
            "products": len(by_product),
            "loo_evaluated": total,
            "loo_accuracy": round(correct / total, 4) if total else None,
            "avg_keypoints": round(float(np.mean([len(f[3]) for f in feats])), 1) if feats else 0,
            "low_texture_images": sum(1 for f in feats if len(f[3]) < 50),
        }
        return TrainResult(artifact=index, metrics=metrics, image_count=len(feats), product_count=len(by_product))

    def _pack(self, feats) -> bytes:
        buf = io.BytesIO()
        arrays = {
            "product_ids": np.array([f[0] for f in feats], dtype="U64"),
            "image_ids": np.array([f[1] for f in feats], dtype="U64"),
            "hists": np.stack([f[4] for f in feats]) if feats else np.zeros((0, 960), np.float32),
            "desc_counts": np.array([len(f[3]) for f in feats], dtype=np.int32),
            "desc_all": np.concatenate([f[3] for f in feats]) if feats else np.zeros((0, 32), np.uint8),
            "pts_all": np.concatenate([f[2] for f in feats]) if feats else np.zeros((0, 2), np.float32),
        }
        np.savez_compressed(buf, **arrays)
        return buf.getvalue()

    def _unpack(self, blob: bytes):
        z = np.load(io.BytesIO(blob), allow_pickle=False)
        counts = z["desc_counts"]
        offs = np.concatenate([[0], np.cumsum(counts)])
        entries = []
        for i in range(len(counts)):
            entries.append((str(z["product_ids"][i]), str(z["image_ids"][i]),
                            z["pts_all"][offs[i]:offs[i + 1]], z["desc_all"][offs[i]:offs[i + 1]], z["hists"][i]))
        return entries

    def _deserialize(self, artifact: bytes):
        return self._unpack(artifact)

    # ------------------------------------------------------------- inference
    def identify_product(self, crop: np.ndarray) -> Match:
        if not hasattr(self, "orb"):
            self.initialize()
        if not self._index:
            return Match(None, 0.0, details={"reason": "no trained model"})
        return self._match(self._features(crop))

    def _match(self, q, exclude: int | None = None) -> Match:
        qpts, qdesc, qhist = q
        min_inl = int(self.config.get("min_inliers", 12))
        best: dict[str, float] = {}
        detail: dict[str, dict] = {}
        for i, (pid, _iid, rpts, rdesc, rhist) in enumerate(self._index):
            if i == exclude:
                continue
            hist_sim = max(0.0, float(cv2.compareHist(qhist, rhist, cv2.HISTCMP_CORREL)))
            inliers = 0
            if len(qdesc) >= 8 and len(rdesc) >= 8:
                knn = self.matcher.knnMatch(qdesc, rdesc, k=2)
                good = [m[0] for m in knn if len(m) == 2 and m[0].distance < 0.75 * m[1].distance]
                if len(good) >= 6:
                    src = qpts[[g.queryIdx for g in good]].reshape(-1, 1, 2)
                    dst = rpts[[g.trainIdx for g in good]].reshape(-1, 1, 2)
                    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 6.0)
                    inliers = int(mask.sum()) if mask is not None else 0
            geo = min(1.0, inliers / (min_inl * 2.5))
            score = 0.8 * geo + 0.2 * hist_sim if inliers >= min_inl else 0.35 * geo + 0.15 * hist_sim
            if score > best.get(pid, -1):
                best[pid] = score
                detail[pid] = {"inliers": inliers, "hist": round(hist_sim, 3)}
        if not best:
            return Match(None, 0.0)
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        top_pid, top = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        # Penalise ambiguous matches: confidence drops when the runner-up is close.
        conf = top * (1.0 - 0.5 * max(0.0, second / top if top else 1.0) ** 4)
        return Match(top_pid, round(float(conf), 4), candidates=[(p, round(s, 4)) for p, s in ranked[:5]],
                     details=detail.get(top_pid, {}))

    def detect_objects(self, image: np.ndarray, stream_state: dict | None = None) -> list[Detection]:
        h, w = image.shape[:2]
        if stream_state is None:
            return [Detection((0, 0, w, h), 1.0, "frame")]
        sub = stream_state.get("mog2")
        if sub is None:
            sub = stream_state["mog2"] = cv2.createBackgroundSubtractorMOG2(history=300, varThreshold=32, detectShadows=True)
            stream_state["frames"] = 0
        small = cv2.resize(image, (w // 2, h // 2)) if max(h, w) > 800 else image
        scale = image.shape[1] / small.shape[1]
        stream_state["frames"] += 1
        if stream_state["frames"] <= 5:  # learn the empty scene quickly
            sub.apply(small, learningRate=-1)
            return []
        # then adapt slowly so objects that stop in view are not absorbed into the background
        mask = sub.apply(small, learningRate=float(self.config.get("background_learning_rate", 0.003)))
        _, mask = cv2.threshold(mask, 200, 255, cv2.THRESH_BINARY)  # drop shadows
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        mask = cv2.dilate(mask, np.ones((9, 9), np.uint8), iterations=2)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = float(self.config.get("min_object_area", 0.01)) * small.shape[0] * small.shape[1]
        out = []
        for c in contours:
            if cv2.contourArea(c) < min_area:
                continue
            x, y, bw, bh = cv2.boundingRect(c)
            out.append(Detection((int(x * scale), int(y * scale), int((x + bw) * scale), int((y + bh) * scale)), 0.9, "moving_object"))
        return out
