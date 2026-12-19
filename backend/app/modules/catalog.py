"""Categories, subcategories, products, reference images and QR codes."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, func, or_, update

from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.images import store_image, ImageValidationError
from app.core.limits import enforce_limit
from app.core.security import verify_password
from app.models import Category, Subcategory, Product, ProductImage, QRCode, StockBalance
from app.services import qr as qrsvc

router = APIRouter(tags=["products"])
MAX_FILES_PER_UPLOAD = 30


def file_url(key: str | None) -> str | None:
    return f"/api/v1/files/{key}" if key else None


# ------------------------------------------------------------------ categories
class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class SubcategoryIn(CategoryIn):
    category_id: uuid.UUID


def _cat_out(c: Category, counts: dict | None = None) -> dict:
    return {"id": str(c.id), "name": c.name, "description": c.description,
            "product_count": (counts or {}).get(c.id, 0),
            "subcategories": [{"id": str(s.id), "name": s.name, "description": s.description, "category_id": str(c.id)}
                              for s in sorted(c.subcategories, key=lambda s: s.name.lower())]}


@router.get("/categories")
def list_categories(ctx: Ctx = Depends(require("products.view"))):
    cats = ctx.db.scalars(select(Category).where(Category.tenant_id == ctx.tenant_id, Category.deleted_at.is_(None))
                          .order_by(func.lower(Category.name))).all()
    counts = dict(ctx.db.execute(select(Product.category_id, func.count()).where(Product.tenant_id == ctx.tenant_id,
                                 Product.deleted_at.is_(None)).group_by(Product.category_id)).all())
    return [_cat_out(c, counts) for c in cats]


def _get_cat(ctx, cid) -> Category:
    c = ctx.db.get(Category, cid)
    if not c or c.deleted_at or c.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Category not found")
    return c


def _dup_cat(ctx, name, exclude=None):
    q = select(Category).where(Category.tenant_id == ctx.tenant_id, Category.deleted_at.is_(None),
                               func.lower(Category.name) == name.lower())
    if exclude:
        q = q.where(Category.id != exclude)
    if ctx.db.scalar(q):
        raise HTTPException(409, "A category with this name already exists")


@router.post("/categories", status_code=201)
def create_category(body: CategoryIn, ctx: Ctx = Depends(require("products.manage"))):
    _dup_cat(ctx, body.name)
    c = Category(tenant_id=ctx.tenant_id, name=body.name.strip(), description=body.description)
    ctx.db.add(c)
    ctx.db.flush()
    audit(ctx.db, ctx, "category.created", "category", c.id, name=c.name)
    ctx.db.commit()
    ctx.db.refresh(c)
    return _cat_out(c)


@router.put("/categories/{cid}")
def update_category(cid: uuid.UUID, body: CategoryIn, ctx: Ctx = Depends(require("products.manage"))):
    c = _get_cat(ctx, cid)
    _dup_cat(ctx, body.name, exclude=c.id)
    c.name, c.description = body.name.strip(), body.description
    audit(ctx.db, ctx, "category.updated", "category", c.id, name=c.name)
    ctx.db.commit()
    return _cat_out(c)


@router.delete("/categories/{cid}")
def delete_category(cid: uuid.UUID, ctx: Ctx = Depends(require("products.manage"))):
    c = _get_cat(ctx, cid)
    n = ctx.db.scalar(select(func.count()).select_from(Product).where(Product.category_id == c.id, Product.deleted_at.is_(None)))
    if n:
        raise HTTPException(409, f"{n} product(s) use this category. Move them to another category first.")
    now = datetime.now(timezone.utc)
    c.deleted_at = now
    ctx.db.execute(update(Subcategory).where(Subcategory.category_id == c.id).values(deleted_at=now))
    audit(ctx.db, ctx, "category.deleted", "category", c.id, name=c.name)
    ctx.db.commit()
    return {"message": "Category deleted"}


@router.post("/subcategories", status_code=201)
def create_subcategory(body: SubcategoryIn, ctx: Ctx = Depends(require("products.manage"))):
    c = _get_cat(ctx, body.category_id)
    if any(s.name.lower() == body.name.lower() for s in c.subcategories):
        raise HTTPException(409, "This subcategory already exists in the category")
    s = Subcategory(tenant_id=ctx.tenant_id, category_id=c.id, name=body.name.strip(), description=body.description)
    ctx.db.add(s)
    ctx.db.flush()
    audit(ctx.db, ctx, "subcategory.created", "subcategory", s.id, name=s.name)
    ctx.db.commit()
    return {"id": str(s.id), "name": s.name, "category_id": str(c.id)}


def _get_sub(ctx, sid) -> Subcategory:
    s = ctx.db.get(Subcategory, sid)
    if not s or s.deleted_at or s.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Subcategory not found")
    return s


@router.put("/subcategories/{sid}")
def update_subcategory(sid: uuid.UUID, body: SubcategoryIn, ctx: Ctx = Depends(require("products.manage"))):
    s = _get_sub(ctx, sid)
    _get_cat(ctx, body.category_id)
    s.name, s.description, s.category_id = body.name.strip(), body.description, body.category_id
    ctx.db.execute(update(Product).where(Product.subcategory_id == s.id).values(category_id=body.category_id))
    audit(ctx.db, ctx, "subcategory.updated", "subcategory", s.id, name=s.name)
    ctx.db.commit()
    return {"id": str(s.id), "name": s.name, "category_id": str(s.category_id)}


@router.delete("/subcategories/{sid}")
def delete_subcategory(sid: uuid.UUID, ctx: Ctx = Depends(require("products.manage"))):
    s = _get_sub(ctx, sid)
    n = ctx.db.scalar(select(func.count()).select_from(Product).where(Product.subcategory_id == s.id, Product.deleted_at.is_(None)))
    if n:
        raise HTTPException(409, f"{n} product(s) use this subcategory. Move them first.")
    s.deleted_at = datetime.now(timezone.utc)
    audit(ctx.db, ctx, "subcategory.deleted", "subcategory", s.id, name=s.name)
    ctx.db.commit()
    return {"message": "Subcategory deleted"}


# ------------------------------------------------------------------ products
class ProductIn(BaseModel):
    sku: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.\-/ ]+$")
    name: str = Field(min_length=1, max_length=200)
    colour: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=5000)
    barcode: str | None = Field(default=None, max_length=120)
    category_id: uuid.UUID | None = None
    subcategory_id: uuid.UUID | None = None
    reorder_level: float = Field(default=0, ge=0)
    unit: str = Field(default="pcs", max_length=20)


def product_out(ctx_db, p: Product, detail: bool = False) -> dict:
    primary = next((i for i in p.images if i.id == p.primary_image_id), p.images[0] if p.images else None)
    bal = ctx_db.get(StockBalance, p.id)
    d = {"id": str(p.id), "sku": p.sku, "name": p.name, "colour": p.colour, "description": p.description, "barcode": p.barcode,
         "category_id": str(p.category_id) if p.category_id else None, "category": p.category.name if p.category else None,
         "subcategory_id": str(p.subcategory_id) if p.subcategory_id else None,
         "subcategory": p.subcategory.name if p.subcategory else None, "training_status": p.training_status,
         "image_url": file_url(primary.storage_key) if primary else None,
         "thumb_url": file_url(primary.thumb_key) if primary else None, "image_count": len(p.images),
         "stock": float(bal.quantity) if bal else 0.0, "reorder_level": float(p.reorder_level), "unit": p.unit,
         "created_at": p.created_at, "updated_at": p.updated_at}
    if detail:
        d["images"] = [{"id": str(i.id), "url": file_url(i.storage_key), "thumb_url": file_url(i.thumb_key),
                        "source": i.source, "is_primary": primary is not None and i.id == primary.id, "created_at": i.created_at}
                       for i in p.images]
        qr = ctx_db.scalar(select(QRCode).where(QRCode.product_id == p.id, QRCode.is_active.is_(True)))
        d["qr"] = {"payload": qr.payload, "version": qr.version, "created_at": qr.created_at} if qr else None
    return d


def _validate_cat(ctx, body: ProductIn):
    if body.category_id:
        _get_cat(ctx, body.category_id)
    if body.subcategory_id:
        s = _get_sub(ctx, body.subcategory_id)
        if body.category_id and s.category_id != body.category_id:
            raise HTTPException(400, "Subcategory does not belong to the selected category")


def _sku_taken(ctx, sku, exclude=None):
    q = select(Product).where(Product.tenant_id == ctx.tenant_id, Product.deleted_at.is_(None), func.lower(Product.sku) == sku.lower())
    if exclude:
        q = q.where(Product.id != exclude)
    if ctx.db.scalar(q):
        raise HTTPException(409, f"SKU {sku} already exists")


def get_product(ctx, pid) -> Product:
    p = ctx.db.get(Product, pid)
    if not p or p.deleted_at or p.tenant_id != ctx.tenant_id:
        raise HTTPException(404, "Product not found")
    return p


@router.get("/products")
def list_products(page: int = 1, page_size: int = 120, q: str | None = None, category_id: uuid.UUID | None = None,
                  subcategory_id: uuid.UUID | None = None, training_status: str | None = None,
                  ctx: Ctx = Depends(require("products.view"))):
    page_size = max(1, min(page_size, 500))
    stmt = select(Product).where(Product.tenant_id == ctx.tenant_id, Product.deleted_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(like), Product.sku.ilike(like), Product.colour.ilike(like)))
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if subcategory_id:
        stmt = stmt.where(Product.subcategory_id == subcategory_id)
    if training_status:
        stmt = stmt.where(Product.training_status == training_status)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = ctx.db.scalars(stmt.order_by(Product.created_at.desc()).offset((max(page, 1) - 1) * page_size).limit(page_size)).unique().all()
    return {"items": [product_out(ctx.db, p) for p in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/products", status_code=201)
def create_product(body: ProductIn, ctx: Ctx = Depends(require("products.manage"))):
    enforce_limit(ctx.db, ctx.tenant_id, "products")
    _validate_cat(ctx, body)
    _sku_taken(ctx, body.sku)
    p = Product(tenant_id=ctx.tenant_id, **body.model_dump())
    p.sku = body.sku.strip()
    ctx.db.add(p)
    ctx.db.flush()
    ctx.db.add(QRCode(tenant_id=ctx.tenant_id, product_id=p.id, payload=qrsvc.new_payload(p.sku)))
    audit(ctx.db, ctx, "product.created", "product", p.id, sku=p.sku, name=p.name)
    ctx.db.commit()
    ctx.db.refresh(p)
    return product_out(ctx.db, p, True)


@router.get("/products/{pid}")
def get_product_detail(pid: uuid.UUID, ctx: Ctx = Depends(require("products.view"))):
    return product_out(ctx.db, get_product(ctx, pid), True)


@router.put("/products/{pid}")
def update_product(pid: uuid.UUID, body: ProductIn, ctx: Ctx = Depends(require("products.manage"))):
    p = get_product(ctx, pid)
    _validate_cat(ctx, body)
    _sku_taken(ctx, body.sku, exclude=p.id)
    before = {"sku": p.sku, "name": p.name}
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    # Stock transactions and detections reference product_id, so history is preserved on edit.
    audit(ctx.db, ctx, "product.updated", "product", p.id, before=before, after={"sku": p.sku, "name": p.name})
    ctx.db.commit()
    ctx.db.refresh(p)
    return product_out(ctx.db, p, True)


@router.delete("/products/{pid}")
def delete_product(pid: uuid.UUID, ctx: Ctx = Depends(require("products.manage"))):
    """Soft delete: product disappears from gallery and identification; stock history is kept."""
    p = get_product(ctx, pid)
    p.deleted_at = datetime.now(timezone.utc)
    ctx.db.execute(update(QRCode).where(QRCode.product_id == p.id).values(is_active=False, revoked_at=p.deleted_at))
    if p.training_status == "completed":
        from app.services.training import request_training
        try:
            request_training(ctx.db, ctx.tenant_id, ctx.user.id)  # rebuild index without this product
        except RuntimeError:
            pass
    audit(ctx.db, ctx, "product.deleted", "product", p.id, sku=p.sku)
    ctx.db.commit()
    return {"message": "Product deleted. Stock history is preserved."}


@router.post("/products/{pid}/images")
async def upload_images(pid: uuid.UUID, files: list[UploadFile] = File(...), source: str = Form("upload"),
                        ctx: Ctx = Depends(require("products.manage"))):
    p = get_product(ctx, pid)
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(400, f"Upload at most {MAX_FILES_PER_UPLOAD} images at a time")
    if source not in ("upload", "camera", "unknown_object"):
        source = "upload"
    existing = {i.content_hash for i in p.images}
    added, skipped = [], []
    for f in files:
        data = await f.read()
        try:
            info = store_image(ctx.tenant_id, f"products/{p.id}", data)
        except ImageValidationError as e:
            skipped.append({"file": f.filename, "reason": str(e)})
            continue
        if info["content_hash"] in existing:
            skipped.append({"file": f.filename, "reason": "Duplicate image (already uploaded for this product)"})
            continue
        existing.add(info["content_hash"])
        img = ProductImage(tenant_id=ctx.tenant_id, product_id=p.id, source=source, **info)
        ctx.db.add(img)
        ctx.db.flush()
        added.append(str(img.id))
        if not p.primary_image_id:
            p.primary_image_id = img.id
    if added:
        p.training_status = "untrained" if p.training_status == "untrained" else "pending"
        audit(ctx.db, ctx, "product.images_added", "product", p.id, count=len(added), source=source)
    ctx.db.commit()
    ctx.db.refresh(p)
    return {"added": added, "skipped": skipped, "product": product_out(ctx.db, p, True)}


@router.delete("/products/{pid}/images/{iid}")
def delete_image(pid: uuid.UUID, iid: uuid.UUID, ctx: Ctx = Depends(require("products.manage"))):
    p = get_product(ctx, pid)
    img = ctx.db.get(ProductImage, iid)
    if not img or img.product_id != p.id or img.deleted_at:
        raise HTTPException(404, "Image not found")
    img.deleted_at = datetime.now(timezone.utc)
    if p.primary_image_id == img.id:
        nxt = next((i for i in p.images if i.id != img.id), None)
        p.primary_image_id = nxt.id if nxt else None
    if p.training_status == "completed":
        p.training_status = "pending"
    audit(ctx.db, ctx, "product.image_deleted", "product", p.id, image_id=str(iid))
    ctx.db.commit()
    return {"message": "Image removed"}


@router.post("/products/{pid}/images/{iid}/primary")
def set_primary(pid: uuid.UUID, iid: uuid.UUID, ctx: Ctx = Depends(require("products.manage"))):
    p = get_product(ctx, pid)
    if not any(i.id == iid for i in p.images):
        raise HTTPException(404, "Image not found")
    p.primary_image_id = iid
    ctx.db.commit()
    return {"message": "Main image updated"}


# ------------------------------------------------------------------ QR
@router.get("/products/{pid}/qr.png")
def qr_png(pid: uuid.UUID, ctx: Ctx = Depends(require("products.view"))):
    p = get_product(ctx, pid)
    qr = ctx.db.scalar(select(QRCode).where(QRCode.product_id == p.id, QRCode.is_active.is_(True)))
    if not qr:
        raise HTTPException(404, "No active QR code")
    return Response(qrsvc.render_png(qr.payload, f"{p.sku}  {p.name}"), media_type="image/png",
                    headers={"Content-Disposition": f'inline; filename="QR-{p.sku}.png"'})


class RegenerateIn(BaseModel):
    password: str
    reason: str = Field(min_length=3, max_length=300)


@router.post("/products/{pid}/qr/regenerate")
def regenerate_qr(pid: uuid.UUID, body: RegenerateIn, ctx: Ctx = Depends(require("products.manage"))):
    """Requires re-entering the user's password. Old printed labels stop working."""
    if not verify_password(body.password, ctx.user.password_hash):
        raise HTTPException(403, "Password is incorrect")
    p = get_product(ctx, pid)
    old = ctx.db.scalar(select(QRCode).where(QRCode.product_id == p.id, QRCode.is_active.is_(True)))
    version = 1
    if old:
        old.is_active, old.revoked_at, old.revoked_by = False, datetime.now(timezone.utc), ctx.user.id
        version = old.version + 1
    ctx.db.add(QRCode(tenant_id=ctx.tenant_id, product_id=p.id, payload=qrsvc.new_payload(p.sku), version=version))
    audit(ctx.db, ctx, "product.qr_regenerated", "product", p.id, reason=body.reason, version=version)
    ctx.db.commit()
    return product_out(ctx.db, p, True)


def resolve_code(db, tenant_id, code: str) -> Product | None:
    """QR payload, barcode or SKU -> product (tenant-scoped)."""
    code = code.strip()
    qr = db.scalar(select(QRCode).where(QRCode.payload == code, QRCode.is_active.is_(True), QRCode.tenant_id == tenant_id))
    if qr:
        return db.get(Product, qr.product_id)
    return db.scalar(select(Product).where(Product.tenant_id == tenant_id, Product.deleted_at.is_(None),
                                           or_(Product.barcode == code, func.lower(Product.sku) == code.lower())))
