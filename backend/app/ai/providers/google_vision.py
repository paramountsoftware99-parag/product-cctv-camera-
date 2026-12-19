"""Google Cloud Vision adapter (REST, API key or service account access token).

Implemented: object localisation (detect_objects) and label-based connection test.
Product identification: requires Google Vision **Product Search** (a product set created in
your GCP project). Configure `project_id`, `location` and `product_set_id`; the adapter then
calls images:annotate with PRODUCT_SEARCH. Training (`trainModel`) is cloud-managed: reference
images must be uploaded to Google Cloud Storage and imported into the product set. That sync
is PENDING in this build; this adapter reports custom_training = "cloud_managed".
Status: requires credentials; untested without a Google Cloud account."""
from __future__ import annotations

import base64

import cv2
import httpx
import numpy as np

from app.ai.base import AIProvider, Capabilities, Detection, Match, TrainResult, TrainingImage

ENDPOINT = "https://vision.googleapis.com/v1/images:annotate"


class GoogleVisionProvider(AIProvider):
    key = "google_vision"
    name = "Google Cloud Vision"
    status_label = "requires_credentials"

    @classmethod
    def capabilities(cls):
        return Capabilities(detect_objects=True, identify_product=True, custom_training="cloud_managed",
                            runs_offline=False, needs_credentials=True,
                            notes="Identification needs a Vision Product Search product set. Export the dataset from Models & Jobs.")

    @classmethod
    def config_schema(cls):
        return [
            {"name": "api_key", "type": "secret", "label": "API key", "required": True},
            {"name": "project_id", "type": "text", "label": "GCP project ID"},
            {"name": "location", "type": "text", "default": "us-west1", "label": "Product Search location"},
            {"name": "product_set_id", "type": "text", "label": "Product set ID"},
        ]

    def initialize(self) -> None:
        if not self.secrets.get("api_key"):
            raise RuntimeError("Google Vision API key is not configured")

    def _call(self, image: np.ndarray, features: list[dict], extra: dict | None = None) -> dict:
        self.initialize()
        ok, jpg = cv2.imencode(".jpg", image)
        body = {"requests": [{"image": {"content": base64.b64encode(jpg.tobytes()).decode()}, "features": features,
                              **({"imageContext": extra} if extra else {})}]}
        r = httpx.post(ENDPOINT, params={"key": self.secrets["api_key"]}, json=body, timeout=20)
        r.raise_for_status()
        resp = r.json()["responses"][0]
        if "error" in resp:
            raise RuntimeError(resp["error"].get("message"))
        return resp

    def detect_objects(self, image, stream_state=None):
        h, w = image.shape[:2]
        resp = self._call(image, [{"type": "OBJECT_LOCALIZATION", "maxResults": 20}])
        out = []
        for o in resp.get("localizedObjectAnnotations", []):
            vs = o["boundingPoly"]["normalizedVertices"]
            xs = [v.get("x", 0) for v in vs]
            ys = [v.get("y", 0) for v in vs]
            out.append(Detection((int(min(xs) * w), int(min(ys) * h), int(max(xs) * w), int(max(ys) * h)), o.get("score", 0), o.get("name")))
        return out

    def identify_product(self, crop):
        c = self.config
        if not (c.get("project_id") and c.get("product_set_id")):
            return Match(None, 0.0, details={"reason": "Product Search not configured"})
        ps = f"projects/{c['project_id']}/locations/{c.get('location', 'us-west1')}/productSets/{c['product_set_id']}"
        resp = self._call(crop, [{"type": "PRODUCT_SEARCH", "maxResults": 5}],
                          {"productSearchParams": {"productSet": ps, "productCategories": ["general-v1"]}})
        results = resp.get("productSearchResults", {}).get("results", [])
        if not results:
            return Match(None, 0.0)
        # Product display names in the product set are our product UUIDs.
        cands = [(r["product"]["displayName"], float(r.get("score", 0))) for r in results]
        return Match(cands[0][0], cands[0][1], candidates=cands)

    def train_model(self, images: list[TrainingImage]) -> TrainResult:
        raise NotImplementedError("Google Vision training is cloud-managed: import reference images into your "
                                  "Product Search product set (automatic sync is pending in this build).")

    def get_provider_status(self):
        try:
            self._call(np.full((64, 64, 3), 255, np.uint8), [{"type": "LABEL_DETECTION", "maxResults": 1}])
            return True, "Connected to Google Cloud Vision"
        except Exception as e:  # noqa: BLE001
            return False, str(e)
