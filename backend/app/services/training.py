"""Training/indexing pipeline. Adding images does NOT train the model; a training job must
run (in the worker) to build a new model version for the selected provider."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import cv2
import numpy as np
from sqlalchemy import select, func, update
from sqlalchemy.orm import Session

from app.adapters.storage.factory import get_storage
from app.ai.base import TrainingImage
from app.ai.registry import active_ai_config, build_provider, model_cache
from app.models import AIModel, Product, ProductImage, ProductTrainingJob
from app.services.jobs import enqueue


def request_training(db: Session, tenant_id, user_id, product_id=None) -> ProductTrainingJob:
    cfg = active_ai_config(db)
    job = ProductTrainingJob(tenant_id=tenant_id, product_id=product_id, provider_key=cfg.key, status="pending",
                             requested_by=user_id)
    db.add(job)
    db.flush()
    if product_id:
        db.execute(update(Product).where(Product.id == product_id).values(training_status="pending"))
    enqueue(db, "train", {"training_job_id": str(job.id)}, tenant_id=tenant_id, max_attempts=1)
    return job


def run_training(db: Session, training_job_id: str) -> None:
    job = db.get(ProductTrainingJob, uuid.UUID(training_job_id))
    if not job:
        return
    tenant_id = job.tenant_id
    job.status, job.started_at, job.error = "processing", datetime.now(timezone.utc), None
    job.attempts += 1
    affected = select(Product.id).where(Product.tenant_id == tenant_id, Product.deleted_at.is_(None),
                                        Product.training_status.in_(["pending", "failed", "untrained"]))
    db.execute(update(Product).where(Product.id.in_(affected)).values(training_status="processing"))
    db.commit()
    try:
        cfg = active_ai_config(db)
        provider = build_provider(cfg)
        rows = db.execute(select(ProductImage, Product).join(Product, Product.id == ProductImage.product_id)
                          .where(ProductImage.tenant_id == tenant_id, ProductImage.deleted_at.is_(None),
                                 Product.deleted_at.is_(None))).all()
        if not rows:
            raise ValueError("No product images to train on. Add reference images first.")
        st = get_storage()
        images = []
        for img, prod in rows:
            arr = cv2.imdecode(np.frombuffer(st.get(img.storage_key), np.uint8), cv2.IMREAD_COLOR)
            if arr is not None:
                images.append(TrainingImage(str(prod.id), str(img.id), arr))
        result = provider.train_model(images)
        version = (db.scalar(select(func.max(AIModel.version)).where(AIModel.tenant_id == tenant_id,
                                                                     AIModel.provider_key == cfg.key)) or 0) + 1
        key = None
        if result.artifact is not None:
            key = f"{tenant_id}/models/{cfg.key}_v{version}.npz"
            st.put(key, result.artifact)
        db.execute(update(AIModel).where(AIModel.tenant_id == tenant_id, AIModel.provider_key == cfg.key).values(is_active=False))
        model = AIModel(tenant_id=tenant_id, provider_key=cfg.key, version=version, status="completed", is_active=True,
                        artifact_key=key, metrics=result.metrics, product_count=result.product_count,
                        image_count=result.image_count)
        db.add(model)
        db.flush()
        trained_ids = {uuid.UUID(t.product_id) for t in images}
        db.execute(update(Product).where(Product.id.in_(trained_ids)).values(training_status="completed"))
        job.status, job.model_id, job.metrics = "completed", model.id, result.metrics
        job.finished_at = datetime.now(timezone.utc)
        # other pending jobs of this tenant are satisfied by this full rebuild
        db.execute(update(ProductTrainingJob).where(ProductTrainingJob.tenant_id == tenant_id,
                                                    ProductTrainingJob.status == "pending",
                                                    ProductTrainingJob.id != job.id)
                   .values(status="completed", model_id=model.id, finished_at=datetime.now(timezone.utc)))
        db.commit()
        model_cache.clear()
    except Exception as e:  # noqa: BLE001
        db.rollback()
        job = db.get(ProductTrainingJob, uuid.UUID(training_job_id))
        job.status, job.error, job.finished_at = "failed", str(e)[:2000], datetime.now(timezone.utc)
        db.execute(update(Product).where(Product.tenant_id == tenant_id, Product.training_status == "processing")
                   .values(training_status="failed"))
        db.commit()
