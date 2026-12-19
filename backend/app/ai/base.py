"""Provider-independent AI interface. Business modules (products, stock, capture, reports)
only talk to this interface through app.ai.registry, never to a concrete provider."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass
class Detection:
    bbox: tuple[int, int, int, int]  # x1, y1, x2, y2 in pixels
    confidence: float
    label: str | None = None  # provider's generic label (e.g. COCO class), not a product


@dataclass
class Match:
    product_id: str | None
    confidence: float  # 0..1
    candidates: list[tuple[str, float]] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class TrainingImage:
    product_id: str
    image_id: str
    image: np.ndarray  # BGR


@dataclass
class TrainResult:
    artifact: bytes | None  # serialised index/model stored by the caller
    metrics: dict[str, Any]
    image_count: int
    product_count: int


@dataclass
class Capabilities:
    detect_objects: bool
    identify_product: bool
    custom_training: str  # "local_index" | "local_finetune" | "cloud_managed" | "none"
    runs_offline: bool
    needs_credentials: bool
    notes: str = ""


class AIProvider(ABC):
    key: str = "base"
    name: str = "Base"
    status_label: str = "implemented"  # implemented | requires_credentials | experimental

    def __init__(self, config: dict | None = None, secrets: dict | None = None):
        self.config = config or {}
        self.secrets = secrets or {}
        self._index: Any = None
        self._model_version: int | None = None

    # ---- lifecycle
    @abstractmethod
    def initialize(self) -> None:
        """Load heavy resources (weights, clients). Raise on failure."""

    @classmethod
    @abstractmethod
    def capabilities(cls) -> Capabilities: ...

    # ---- inference
    @abstractmethod
    def detect_objects(self, image: np.ndarray, stream_state: dict | None = None) -> list[Detection]:
        """Find candidate objects. stream_state is a per-camera dict for stateful detectors (motion)."""

    @abstractmethod
    def identify_product(self, crop: np.ndarray) -> Match:
        """Match a crop against the loaded product index/model."""

    # ---- training
    @abstractmethod
    def train_model(self, images: list[TrainingImage]) -> TrainResult:
        """Build a new model/index version from all reference images."""

    def load_artifact(self, artifact: bytes | None, version: int) -> None:
        self._model_version = version
        self._index = self._deserialize(artifact) if artifact else None

    def _deserialize(self, artifact: bytes) -> Any:
        return None

    def get_confidence(self, match: Match) -> float:
        return float(match.confidence)

    def get_provider_status(self) -> tuple[bool, str]:
        try:
            self.initialize()
            return True, "Ready"
        except Exception as e:  # noqa: BLE001
            return False, str(e)

    def get_model_version(self) -> int | None:
        return self._model_version

    def has_index(self) -> bool:
        return self._index is not None

    @classmethod
    def config_schema(cls) -> list[dict]:
        """Fields shown on the admin Technology Configuration page."""
        return []
