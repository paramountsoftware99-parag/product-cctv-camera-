"""AWS Rekognition adapter (boto3). Requires `pip install boto3` and AWS credentials.

Implemented: detect_labels-based object detection; identification through Rekognition
**Custom Labels** when `project_version_arn` is configured (labels must equal product SKUs).
Training is cloud-managed in AWS (dataset + training run in the Custom Labels console/API);
automated dataset export is PENDING. Status: requires credentials; untested without an AWS account."""
from __future__ import annotations

import cv2

from app.ai.base import AIProvider, Capabilities, Detection, Match, TrainResult


class AWSRekognitionProvider(AIProvider):
    key = "aws_rekognition"
    name = "AWS Rekognition"
    status_label = "requires_credentials"

    @classmethod
    def capabilities(cls):
        return Capabilities(detect_objects=True, identify_product=True, custom_training="cloud_managed",
                            runs_offline=False, needs_credentials=True,
                            notes="Identification needs a trained Custom Labels model (labels = SKUs). Export the dataset from Models & Jobs.")

    @classmethod
    def config_schema(cls):
        return [
            {"name": "region", "type": "text", "default": "us-east-1", "label": "AWS region", "required": True},
            {"name": "access_key_id", "type": "secret", "label": "Access key ID"},
            {"name": "secret_access_key", "type": "secret", "label": "Secret access key"},
            {"name": "project_version_arn", "type": "text", "label": "Custom Labels model version ARN"},
        ]

    def initialize(self):
        try:
            import boto3
        except ImportError as e:
            raise RuntimeError("boto3 is not installed on the server (pip install boto3)") from e
        kw = {"region_name": self.config.get("region", "us-east-1")}
        if self.secrets.get("access_key_id"):
            kw.update(aws_access_key_id=self.secrets["access_key_id"], aws_secret_access_key=self.secrets.get("secret_access_key"))
        self.client = boto3.client("rekognition", **kw)

    def _bytes(self, img):
        return cv2.imencode(".jpg", img)[1].tobytes()

    def detect_objects(self, image, stream_state=None):
        if not hasattr(self, "client"):
            self.initialize()
        h, w = image.shape[:2]
        resp = self.client.detect_labels(Image={"Bytes": self._bytes(image)}, MaxLabels=20)
        out = []
        for lab in resp.get("Labels", []):
            for inst in lab.get("Instances", []):
                b = inst["BoundingBox"]
                out.append(Detection((int(b["Left"] * w), int(b["Top"] * h), int((b["Left"] + b["Width"]) * w),
                                      int((b["Top"] + b["Height"]) * h)), inst.get("Confidence", 0) / 100, lab["Name"]))
        return out

    def identify_product(self, crop):
        arn = self.config.get("project_version_arn")
        if not arn:
            return Match(None, 0.0, details={"reason": "Custom Labels model not configured"})
        if not hasattr(self, "client"):
            self.initialize()
        resp = self.client.detect_custom_labels(ProjectVersionArn=arn, Image={"Bytes": self._bytes(crop)}, MaxResults=5)
        labels = resp.get("CustomLabels", [])
        if not labels:
            return Match(None, 0.0)
        # Label names are SKUs; the recognition service maps SKU -> product id.
        cands = [("sku:" + l["Name"], l["Confidence"] / 100) for l in labels]
        return Match(cands[0][0], cands[0][1], candidates=cands)

    def train_model(self, images) -> TrainResult:
        raise NotImplementedError("AWS Rekognition Custom Labels training is cloud-managed; automated dataset export is pending.")

    def get_provider_status(self):
        try:
            self.initialize()
            self.client.describe_projects(MaxResults=1)
            return True, "Connected to AWS Rekognition"
        except Exception as e:  # noqa: BLE001
            return False, str(e)
