"""Database entities. Every company-owned table includes tenant_id (TenantMixin) and is
protected by Postgres row-level security (see alembic migration 0001)."""
import uuid
from datetime import datetime, date
from decimal import Decimal

from sqlalchemy import (
    Boolean, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, Index, func,
    CheckConstraint, BigInteger, text, FetchedValue,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, SoftDeleteMixin, TenantMixin, uuid_pk

UUIDT = UUID(as_uuid=True)


# ---------------------------------------------------------------- SaaS / tenants
class Tenant(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)  # active | suspended
    contact_email: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)


class Subscription(Base, TimestampMixin):
    __tablename__ = "subscriptions"
    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("tenants.id"), unique=True, nullable=False)
    plan: Mapped[str] = mapped_column(String(50), default="standard", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    max_products: Mapped[int] = mapped_column(Integer, default=1000, nullable=False)
    max_cameras: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    max_users: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)


# ---------------------------------------------------------------- identity
class User(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("tenants.id"), index=True)  # null => super admin
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    username: Mapped[str] = mapped_column(String(80), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(50))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_company_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    roles = relationship("Role", secondary="user_roles", lazy="selectin")
    __table_args__ = (
        Index("uq_users_email", func.lower(email), unique=True),
        Index("uq_users_username", func.lower(username), unique=True),
    )


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Permission(Base):
    """Global catalogue of permission codes, e.g. products.view / products.manage."""
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(80), primary_key=True)
    module: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)


class Role(Base, TenantMixin, TimestampMixin):
    __tablename__ = "roles"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    permissions: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)  # list of permission codes
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("tenants.id"), index=True, nullable=False)


# ---------------------------------------------------------------- catalogue
class Category(Base, TenantMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "categories"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    subcategories = relationship("Subcategory", back_populates="category", lazy="selectin",
                                 primaryjoin="and_(Category.id==Subcategory.category_id, Subcategory.deleted_at.is_(None))")
    __table_args__ = (Index("uq_category_name", "tenant_id", func.lower(name), unique=True, postgresql_where=text("deleted_at IS NULL")),)


class Subcategory(Base, TenantMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "subcategories"
    id: Mapped[uuid.UUID] = uuid_pk()
    category_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("categories.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    category = relationship("Category", back_populates="subcategories")


class Product(Base, TenantMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "products"
    id: Mapped[uuid.UUID] = uuid_pk()
    sku: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    colour: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    barcode: Mapped[str | None] = mapped_column(String(120))
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("categories.id"), index=True)
    subcategory_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("subcategories.id"), index=True)
    primary_image_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    training_status: Mapped[str] = mapped_column(String(20), default="untrained", nullable=False)  # untrained|pending|processing|completed|failed
    reorder_level: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="pcs", nullable=False)
    category = relationship("Category", lazy="joined")
    subcategory = relationship("Subcategory", lazy="joined")
    images = relationship("ProductImage", lazy="selectin", order_by="ProductImage.created_at",
                          primaryjoin="and_(Product.id==ProductImage.product_id, ProductImage.deleted_at.is_(None))")
    __table_args__ = (
        Index("uq_product_sku", "tenant_id", func.lower(sku), unique=True, postgresql_where=text("deleted_at IS NULL")),
        Index("ix_products_tenant_name", "tenant_id", "name"),
    )


class ProductImage(Base, TenantMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "product_images"
    id: Mapped[uuid.UUID] = uuid_pk()
    product_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("products.id"), index=True, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    thumb_key: Mapped[str | None] = mapped_column(String(500))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # sha256 for duplicate prevention
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(30), default="upload", nullable=False)  # upload|camera|unknown_object
    __table_args__ = (Index("uq_product_image_hash", "product_id", "content_hash", unique=True, postgresql_where=text("deleted_at IS NULL")),)


class QRCode(Base, TenantMixin, TimestampMixin):
    __tablename__ = "qr_codes"
    id: Mapped[uuid.UUID] = uuid_pk()
    product_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("products.id"), index=True, nullable=False)
    payload: Mapped[str] = mapped_column(String(300), unique=True, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


class BarcodeRecord(Base, TenantMixin, TimestampMixin):
    """Every scan from a QR/barcode scanner (USB HID, Bluetooth, camera)."""
    __tablename__ = "barcode_records"
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(300), nullable=False)
    symbology: Mapped[str] = mapped_column(String(30), default="unknown", nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("products.id"))
    device_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("devices.id"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("users.id"))
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    stock_transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


# ---------------------------------------------------------------- AI
class AIProviderConfig(Base, TimestampMixin):
    """Platform-level provider registry (Super Admin). category: ai|database|storage|camera|scanner|notification|cloud"""
    __tablename__ = "ai_providers"
    id: Mapped[uuid.UUID] = uuid_pk()
    category: Mapped[str] = mapped_column(String(30), default="ai", nullable=False)
    key: Mapped[str] = mapped_column(String(60), nullable=False)  # adapter key, e.g. opencv_local, yolo, google_vision
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)  # non-secret settings
    secrets_encrypted: Mapped[str | None] = mapped_column(Text)  # Fernet-encrypted JSON
    connection_status: Mapped[str] = mapped_column(String(20), default="unknown", nullable=False)
    status_message: Mapped[str | None] = mapped_column(Text)
    version: Mapped[str | None] = mapped_column(String(50))
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("category", "key"),)


class ProviderConfigHistory(Base):
    __tablename__ = "provider_config_history"
    id: Mapped[uuid.UUID] = uuid_pk()
    provider_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("ai_providers.id"), index=True, nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)  # non-secret snapshot for rollback
    secrets_encrypted: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AIModel(Base, TenantMixin, TimestampMixin):
    """A trained/indexed model version for one tenant and one provider."""
    __tablename__ = "ai_models"
    id: Mapped[uuid.UUID] = uuid_pk()
    provider_key: Mapped[str] = mapped_column(String(60), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    artifact_key: Mapped[str | None] = mapped_column(String(500))
    metrics: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    product_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    image_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id", "provider_key", "version"),)


class ProductTrainingJob(Base, TenantMixin, TimestampMixin):
    __tablename__ = "product_training_jobs"
    id: Mapped[uuid.UUID] = uuid_pk()
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("products.id"), index=True)  # null = full retrain
    provider_key: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)  # pending|processing|completed|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    model_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("ai_models.id"))
    metrics: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductEmbedding(Base, TenantMixin):
    """Feature index for providers that match by embeddings/descriptors (opencv_local, yolo)."""
    __tablename__ = "product_embeddings"
    id: Mapped[uuid.UUID] = uuid_pk()
    model_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("ai_models.id", ondelete="CASCADE"), index=True, nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("products.id"), index=True, nullable=False)
    image_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("product_images.id"), nullable=False)
    features_key: Mapped[str] = mapped_column(String(500), nullable=False)  # stored blob (npz)


# ---------------------------------------------------------------- cameras & devices
class Device(Base, TenantMixin, TimestampMixin, SoftDeleteMixin):
    """Any input device: cameras, scanners, gateways. Cameras get extra config in `cameras`."""
    __tablename__ = "devices"
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(40), nullable=False)  # human id e.g. CAM-0001 / SCN-0001
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    device_type: Mapped[str] = mapped_column(String(30), nullable=False)  # cctv|nvr|dvr|ip|wifi|android|iphone|webcam|usb|bluetooth_scanner|qr_scanner|barcode_scanner|gateway
    connection_type: Mapped[str] = mapped_column(String(30), nullable=False)  # rtsp|onvif|http_snapshot|browser|gateway|hid|bluetooth|mobile
    location: Mapped[str | None] = mapped_column(String(200))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="offline", nullable=False)  # online|offline|error|disabled
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    __table_args__ = (Index("uq_device_code", "tenant_id", "code", unique=True),)


class Camera(Base, TenantMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "cameras"
    id: Mapped[uuid.UUID] = uuid_pk()
    device_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("devices.id"), unique=True, nullable=False)
    port: Mapped[int | None] = mapped_column(Integer)
    rtsp_path: Mapped[str | None] = mapped_column(String(300))  # path portion, no credentials
    onvif_port: Mapped[int | None] = mapped_column(Integer)
    onvif_profile: Mapped[str | None] = mapped_column(String(120))
    channel: Mapped[int | None] = mapped_column(Integer)  # NVR/DVR channel
    resolution: Mapped[str | None] = mapped_column(String(20))
    frame_rate: Mapped[int | None] = mapped_column(Integer)
    process_fps: Mapped[float] = mapped_column(Float, default=2.0, nullable=False)
    monitoring: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rules: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)  # camera-wise stock rules override
    device = relationship("Device", lazy="joined")


class CameraCredential(Base, TenantMixin, TimestampMixin):
    """Encrypted at rest; never returned by the API."""
    __tablename__ = "camera_credentials"
    id: Mapped[uuid.UUID] = uuid_pk()
    camera_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("cameras.id", ondelete="CASCADE"), unique=True, nullable=False)
    username_encrypted: Mapped[str | None] = mapped_column(Text)
    password_encrypted: Mapped[str | None] = mapped_column(Text)


class CameraArea(Base, TenantMixin, TimestampMixin):
    __tablename__ = "camera_areas"
    id: Mapped[uuid.UUID] = uuid_pk()
    camera_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("cameras.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    area_type: Mapped[str] = mapped_column(String(20), nullable=False)  # counting_zone|ignore_zone|entry_line|exit_line
    shape: Mapped[str] = mapped_column(String(20), nullable=False)  # rectangle|polygon|line
    points: Mapped[list] = mapped_column(JSONB, nullable=False)  # normalised [[x,y],...] 0..1
    direction: Mapped[str | None] = mapped_column(String(20))  # for lines: in_when_crossing 'left_to_right' etc
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class DeviceConnection(Base, TenantMixin):
    """Connection log (connect/disconnect/test results) for the Device Connection report."""
    __tablename__ = "device_connections"
    id: Mapped[uuid.UUID] = uuid_pk()
    device_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("devices.id"), index=True, nullable=False)
    event: Mapped[str] = mapped_column(String(30), nullable=False)  # connected|disconnected|test_ok|test_failed|error
    message: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


# ---------------------------------------------------------------- detection
class ObjectDetection(Base, TenantMixin):
    __tablename__ = "object_detections"
    id: Mapped[uuid.UUID] = uuid_pk()
    camera_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("cameras.id"), index=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("products.id"), index=True)
    track_id: Mapped[str | None] = mapped_column(String(60))
    label: Mapped[str | None] = mapped_column(String(120))
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # identified|unknown|review
    bbox: Mapped[list | None] = mapped_column(JSONB)
    provider_key: Mapped[str] = mapped_column(String(60), nullable=False)
    model_version: Mapped[int | None] = mapped_column(Integer)
    image_key: Mapped[str | None] = mapped_column(String(500))
    movement: Mapped[str | None] = mapped_column(String(20))  # in|out|none|uncertain
    stock_transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    reviewed: Mapped[bool | None] = mapped_column(Boolean)  # accuracy feedback: True correct / False wrong
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class ObjectTrackingEvent(Base, TenantMixin):
    __tablename__ = "object_tracking_events"
    id: Mapped[uuid.UUID] = uuid_pk()
    camera_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("cameras.id"), index=True, nullable=False)
    track_id: Mapped[str] = mapped_column(String(60), nullable=False)
    event: Mapped[str] = mapped_column(String(30), nullable=False)  # created|crossed_entry|crossed_exit|entered_zone|lost|counted|suppressed
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class UnknownObject(Base, TenantMixin, TimestampMixin):
    __tablename__ = "unknown_objects"
    id: Mapped[uuid.UUID] = uuid_pk()
    detection_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("object_detections.id"))
    camera_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("cameras.id"), index=True)
    location: Mapped[str | None] = mapped_column(String(200))
    image_key: Mapped[str] = mapped_column(String(500), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    best_guess_product_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    status: Mapped[str] = mapped_column(String(20), default="new", nullable=False)  # new|assigned|ignored|trained
    assigned_product_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("products.id"))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


# ---------------------------------------------------------------- stock
class StockBalance(Base, TenantMixin):
    __tablename__ = "stock_balances"
    product_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("products.id"), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class StockTransaction(Base, TenantMixin):
    """Append-only ledger. UPDATE/DELETE are blocked by a database trigger."""
    __tablename__ = "stock_transactions"
    id: Mapped[uuid.UUID] = uuid_pk()
    number: Mapped[int] = mapped_column(BigInteger, server_default=FetchedValue(), nullable=False)  # human-friendly sequential id (global sequence)
    product_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("products.id"), index=True, nullable=False)
    sku: Mapped[str] = mapped_column(String(80), nullable=False)
    txn_type: Mapped[str] = mapped_column(String(20), nullable=False)  # in|out|adjustment
    source: Mapped[str] = mapped_column(String(20), nullable=False)  # manual|camera|qr|barcode|correction
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)  # signed delta
    previous_stock: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    new_stock: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    camera_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("cameras.id"), index=True)
    detection_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("users.id"))
    reference: Mapped[str | None] = mapped_column(String(200))
    remarks: Mapped[str | None] = mapped_column(Text)
    reverses_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True, nullable=False)
    __table_args__ = (
        CheckConstraint("txn_type in ('in','out','adjustment')"),
        Index("ix_stock_txn_tenant_created", "tenant_id", "created_at"),
    )


class PendingReview(Base, TenantMixin, TimestampMixin):
    """Stock movements the counting engine was not certain about (direction/quantity)."""
    __tablename__ = "pending_reviews"
    id: Mapped[uuid.UUID] = uuid_pk()
    detection_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("object_detections.id"))
    camera_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("cameras.id"))
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("products.id"))
    suggested_type: Mapped[str | None] = mapped_column(String(20))
    suggested_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=1, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)  # open|approved|rejected
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    stock_transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


class StockRuleSet(Base, TenantMixin, TimestampMixin):
    """Tenant-wide stock calculation rules (camera rules override via cameras.rules)."""
    __tablename__ = "stock_rules"
    id: Mapped[uuid.UUID] = uuid_pk()
    rules: Mapped[dict] = mapped_column(JSONB, nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id"),)


# ---------------------------------------------------------------- jobs, audit, settings, reports
class Job(Base):
    """Postgres-backed job queue (SELECT ... FOR UPDATE SKIP LOCKED). tenant_id nullable for platform jobs."""
    __tablename__ = "jobs"
    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("tenants.id"), index=True)
    kind: Mapped[str] = mapped_column(String(60), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False)  # queued|running|done|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    locked_by: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    __table_args__ = (Index("ix_jobs_pick", "status", "run_after"),)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("tenants.id"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity: Mapped[str | None] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(60))
    details: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class SystemSetting(Base, TimestampMixin):
    """Key/value settings. tenant_id null => platform setting."""
    __tablename__ = "system_settings"
    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("tenants.id"), index=True)
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    __table_args__ = (Index("uq_setting", text("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"), "key", unique=True),)


class SavedReport(Base, TenantMixin, TimestampMixin):
    __tablename__ = "reports"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    report_type: Mapped[str] = mapped_column(String(60), nullable=False)
    filters: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
