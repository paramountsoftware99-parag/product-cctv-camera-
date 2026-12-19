"""YOLO provider (Ultralytics). Runs offline after weights are downloaded once.

Detection: YOLO object detector (COCO classes) or motion fallback for product types YOLO
was not trained on (configurable `detection_mode`).
Identification: few-shot visual embedding matching. Each reference image is embedded with a
YOLO classification backbone; crops are matched by cosine similarity.
Training: builds the embedding index (no GPU needed). Full custom YOLO fine-tuning needs a
labelled bounding-box dataset and a GPU; it is reported as a separate capability (pending)."""
from __future__ import annotations

import io
import os

import numpy as np

from app.ai.base import AIProvider, Capabilities, Detection, Match, TrainResult, TrainingImage
from app.ai.providers.opencv_local import OpenCVLocalProvider

_MODELS: dict[str, object] = {}


def _load(name: str):
    if name not in _MODELS:
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise RuntimeError("YOLO needs the 'ultralytics' package. Docker: set WITH_YOLO=1 in .env and run "
                               "'docker compose up -d --build'. Manual install: pip install ultralytics") from e
        from app.core.config import get_settings
        os.makedirs(get_settings().model_cache_dir, exist_ok=True)
        path = os.path.join(get_settings().model_cache_dir, name)
        if not os.path.exists(path):  # first use: download official weights into the cache dir
            cwd = os.getcwd()
            os.chdir(get_settings().model_cache_dir)
            try:
                YOLO(name)
            finally:
                os.chdir(cwd)
        _MODELS[name] = YOLO(path)
    return _MODELS[name]


class YOLOProvider(AIProvider):
    key = "yolo"
    name = "YOLO (Ultralytics) + embedding matcher"

    @classmethod
    def capabilities(cls):
        return Capabilities(detect_objects=True, identify_product=True, custom_training="local_index",
                            runs_offline=True, needs_credentials=False,
                            notes="Embedding index training. Custom detector fine-tuning: pending (needs labelled boxes + GPU).")

    @classmethod
    def config_schema(cls):
        return [
            {"name": "detector_weights", "type": "text", "default": "yolov8n.pt", "label": "Detector weights"},
            {"name": "embedder_weights", "type": "text", "default": "yolov8n-cls.pt", "label": "Embedding weights"},
            {"name": "detection_mode", "type": "select", "options": ["yolo", "motion", "yolo+motion"], "default": "yolo+motion",
             "label": "Detection mode"},
            {"name": "detector_confidence", "type": "number", "default": 0.35, "label": "Detector min confidence"},
        ]

    def initialize(self) -> None:
        self.detector = _load(self.config.get("detector_weights", "yolov8n.pt"))
        self.embedder = _load(self.config.get("embedder_weights", "yolov8n-cls.pt"))
        self._motion = OpenCVLocalProvider(self.config)
        self._motion.initialize()

    def _embed(self, img: np.ndarray) -> np.ndarray:
        v = self.embedder.embed(img, verbose=False)[0].cpu().numpy().astype(np.float32)
        return v / (np.linalg.norm(v) + 1e-9)

    def train_model(self, images: list[TrainingImage]) -> TrainResult:
        self.initialize()
        vecs = [self._embed(t.image) for t in images]
        pids = [t.product_id for t in images]
        buf = io.BytesIO()
        np.savez_compressed(buf, vecs=np.stack(vecs) if vecs else np.zeros((0, 1), np.float32),
                            product_ids=np.array(pids, dtype="U64"), image_ids=np.array([t.image_id for t in images], dtype="U64"))
        self._index = self._deserialize(buf.getvalue())
        counts: dict[str, int] = {}
        for p in pids:
            counts[p] = counts.get(p, 0) + 1
        correct = total = 0
        for i, p in enumerate(pids):
            if counts[p] < 2:
                continue
            m = self._match(vecs[i], exclude=i)
            total += 1
            correct += int(m.product_id == p)
        return TrainResult(buf.getvalue(), {"reference_images": len(vecs), "products": len(counts), "loo_evaluated": total,
                                            "loo_accuracy": round(correct / total, 4) if total else None},
                           len(vecs), len(counts))

    def _deserialize(self, artifact: bytes):
        z = np.load(io.BytesIO(artifact), allow_pickle=False)
        return {"vecs": z["vecs"], "pids": [str(p) for p in z["product_ids"]]}

    def identify_product(self, crop: np.ndarray) -> Match:
        if not hasattr(self, "embedder"):
            self.initialize()
        if not self._index or len(self._index["pids"]) == 0:
            return Match(None, 0.0, details={"reason": "no trained model"})
        return self._match(self._embed(crop))

    def _match(self, v: np.ndarray, exclude: int | None = None) -> Match:
        sims = self._index["vecs"] @ v
        best: dict[str, float] = {}
        for i, (pid, s) in enumerate(zip(self._index["pids"], sims)):
            if i == exclude:
                continue
            best[pid] = max(best.get(pid, -1.0), float(s))
        if not best:
            return Match(None, 0.0)
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        top_pid, top = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        # Map cosine similarity to 0..1 confidence: <=0.6 -> 0, >=0.95 -> 1, then penalise small margins.
        conf = float(np.clip((top - 0.6) / 0.35, 0, 1)) * float(np.clip((top - second) / 0.05, 0.3, 1.0))
        return Match(top_pid, round(conf, 4), candidates=[(p, round(s, 4)) for p, s in ranked[:5]],
                     details={"cosine": round(top, 4), "margin": round(top - second, 4)})

    def detect_objects(self, image: np.ndarray, stream_state: dict | None = None) -> list[Detection]:
        if not hasattr(self, "detector"):
            self.initialize()
        mode = self.config.get("detection_mode", "yolo+motion")
        dets: list[Detection] = []
        if "yolo" in mode:
            r = self.detector.predict(image, verbose=False, conf=float(self.config.get("detector_confidence", 0.35)))[0]
            names = r.names
            for b in r.boxes:
                x1, y1, x2, y2 = (int(v) for v in b.xyxy[0].tolist())
                if names[int(b.cls)] == "person":
                    continue  # people are never stock
                dets.append(Detection((x1, y1, x2, y2), float(b.conf), names[int(b.cls)]))
        if "motion" in mode and stream_state is not None:
            for d in self._motion.detect_objects(image, stream_state):
                if not any(_iou(d.bbox, e.bbox) > 0.3 for e in dets):
                    dets.append(d)
        if not dets and stream_state is None:
            h, w = image.shape[:2]
            dets.append(Detection((0, 0, w, h), 1.0, "frame"))
        return dets


def _iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua else 0.0
