"""Reporting engine: 12 reports, shared filters, search, sort, pagination, Excel/PDF export.
Each report is a SQL select of labelled columns; the engine wraps it for search/sort/paging."""
import io
import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select, func, case, cast, String, literal, and_, extract, Date

from app.core.audit import audit
from app.core.deps import Ctx, require
from app.models import (StockTransaction, Product, Category, Subcategory, Camera, Device, User, ObjectDetection,
                        UnknownObject, StockBalance, AuditLog, DeviceConnection)

router = APIRouter(prefix="/reports", tags=["reports"])

REPORTS = {
    "identification": "Product Identification Report",
    "stock_in": "Stock In Report",
    "stock_out": "Stock Out Report",
    "current_stock": "Current Stock Report",
    "unknown_objects": "Unknown Object Report",
    "camera_wise": "Camera-wise Report",
    "date_wise": "Date-wise Report",
    "time_wise": "Time-wise Report",
    "user_activity": "User Activity Report",
    "ai_accuracy": "AI Detection Accuracy Report",
    "device_connection": "Device Connection Report",
    "stock_adjustment": "Stock Adjustment Report",
}


class F:
    def __init__(self, date_from=None, date_to=None, product_id=None, sku=None, category_id=None, subcategory_id=None,
                 camera_id=None, user_id=None, txn_type=None, status=None, tz_offset_minutes=0):
        self.date_from, self.date_to = date_from, date_to
        self.product_id, self.sku, self.category_id, self.subcategory_id = product_id, sku, category_id, subcategory_id
        self.camera_id, self.user_id, self.txn_type, self.status = camera_id, user_id, txn_type, status

    def dates(self, col):
        c = []
        if self.date_from:
            c.append(col >= datetime.combine(self.date_from, time.min, timezone.utc))
        if self.date_to:
            c.append(col < datetime.combine(self.date_to + timedelta(days=1), time.min, timezone.utc))
        return c

    def product(self, pcol):
        c = []
        if self.product_id:
            c.append(Product.id == self.product_id)
        if self.sku:
            c.append(Product.sku.ilike(f"%{self.sku}%"))
        if self.category_id:
            c.append(Product.category_id == self.category_id)
        if self.subcategory_id:
            c.append(Product.subcategory_id == self.subcategory_id)
        return c


def _txn_report(t, f: F, types):
    U = User
    stmt = (select(StockTransaction.number.label("txn_no"), StockTransaction.created_at.label("date_time"),
                   StockTransaction.sku.label("sku"), Product.name.label("product"), Category.name.label("category"),
                   StockTransaction.txn_type.label("type"), StockTransaction.source.label("source"),
                   StockTransaction.quantity.label("quantity"), StockTransaction.previous_stock.label("previous_stock"),
                   StockTransaction.new_stock.label("new_stock"), Device.code.label("camera"), U.full_name.label("user"),
                   StockTransaction.reference.label("reference"), StockTransaction.remarks.label("remarks"))
            .join(Product, Product.id == StockTransaction.product_id).outerjoin(Category, Category.id == Product.category_id)
            .outerjoin(Camera, Camera.id == StockTransaction.camera_id).outerjoin(Device, Device.id == Camera.device_id)
            .outerjoin(U, U.id == StockTransaction.user_id)
            .where(StockTransaction.tenant_id == t, StockTransaction.txn_type.in_(types),
                   *f.dates(StockTransaction.created_at), *f.product(Product)))
    if f.camera_id:
        stmt = stmt.where(StockTransaction.camera_id == f.camera_id)
    if f.user_id:
        stmt = stmt.where(StockTransaction.user_id == f.user_id)
    if f.txn_type and f.txn_type in types:
        stmt = stmt.where(StockTransaction.txn_type == f.txn_type)
    return stmt


def build(kind: str, t, f: F):
    if kind == "stock_in":
        return _txn_report(t, f, ["in"])
    if kind == "stock_out":
        return _txn_report(t, f, ["out"])
    if kind == "stock_adjustment":
        return _txn_report(t, f, ["adjustment"])
    if kind == "current_stock":
        return (select(Product.sku.label("sku"), Product.name.label("product"), Category.name.label("category"),
                       Subcategory.name.label("subcategory"), Product.colour.label("colour"),
                       func.coalesce(StockBalance.quantity, 0).label("quantity"), Product.unit.label("unit"),
                       Product.reorder_level.label("reorder_level"), StockBalance.updated_at.label("last_movement"))
                .outerjoin(StockBalance, StockBalance.product_id == Product.id)
                .outerjoin(Category, Category.id == Product.category_id).outerjoin(Subcategory, Subcategory.id == Product.subcategory_id)
                .where(Product.tenant_id == t, Product.deleted_at.is_(None), *f.product(Product)))
    if kind == "identification":
        stmt = (select(ObjectDetection.created_at.label("date_time"), Device.code.label("camera"), Device.location.label("location"),
                       Product.sku.label("sku"), Product.name.label("product"), ObjectDetection.status.label("status"),
                       (ObjectDetection.confidence * 100).label("confidence_pct"), ObjectDetection.movement.label("movement"),
                       ObjectDetection.provider_key.label("provider"), ObjectDetection.model_version.label("model_version"),
                       ObjectDetection.track_id.label("track_id"))
                .outerjoin(Product, Product.id == ObjectDetection.product_id)
                .outerjoin(Camera, Camera.id == ObjectDetection.camera_id).outerjoin(Device, Device.id == Camera.device_id)
                .where(ObjectDetection.tenant_id == t, *f.dates(ObjectDetection.created_at)))
        if f.product_id or f.sku or f.category_id or f.subcategory_id:
            stmt = stmt.where(*f.product(Product))
        if f.camera_id:
            stmt = stmt.where(ObjectDetection.camera_id == f.camera_id)
        if f.status:
            stmt = stmt.where(ObjectDetection.status == f.status)
        return stmt
    if kind == "unknown_objects":
        stmt = (select(UnknownObject.created_at.label("date_time"), Device.code.label("camera"), UnknownObject.location.label("location"),
                       (UnknownObject.confidence * 100).label("confidence_pct"), UnknownObject.status.label("status"),
                       Product.sku.label("assigned_sku"), UnknownObject.image_key.label("image"))
                .outerjoin(Camera, Camera.id == UnknownObject.camera_id).outerjoin(Device, Device.id == Camera.device_id)
                .outerjoin(Product, Product.id == UnknownObject.assigned_product_id)
                .where(UnknownObject.tenant_id == t, *f.dates(UnknownObject.created_at)))
        if f.camera_id:
            stmt = stmt.where(UnknownObject.camera_id == f.camera_id)
        if f.status:
            stmt = stmt.where(UnknownObject.status == f.status)
        return stmt
    if kind == "camera_wise":
        det = (select(ObjectDetection.camera_id.label("cid"), func.count().label("detections"),
                      func.count().filter(ObjectDetection.status == "identified").label("identified"),
                      func.count().filter(ObjectDetection.status == "unknown").label("unknown"),
                      func.count().filter(ObjectDetection.status == "review").label("review"),
                      func.avg(ObjectDetection.confidence).label("avg_conf"))
               .where(ObjectDetection.tenant_id == t, *f.dates(ObjectDetection.created_at)).group_by(ObjectDetection.camera_id).subquery())
        tx = (select(StockTransaction.camera_id.label("cid"),
                     func.coalesce(func.sum(StockTransaction.quantity).filter(StockTransaction.txn_type == "in"), 0).label("stock_in"),
                     func.coalesce(-func.sum(StockTransaction.quantity).filter(StockTransaction.txn_type == "out"), 0).label("stock_out"))
              .where(StockTransaction.tenant_id == t, *f.dates(StockTransaction.created_at)).group_by(StockTransaction.camera_id).subquery())
        stmt = (select(Device.code.label("camera"), Device.name.label("name"), Device.location.label("location"),
                       Device.device_type.label("type"), Device.status.label("status"),
                       func.coalesce(det.c.detections, 0).label("detections"), func.coalesce(det.c.identified, 0).label("identified"),
                       func.coalesce(det.c.unknown, 0).label("unknown"), func.coalesce(det.c.review, 0).label("review"),
                       func.round(cast(func.coalesce(det.c.avg_conf, 0) * 100, __import__("sqlalchemy").Numeric), 1).label("avg_confidence_pct"),
                       func.coalesce(tx.c.stock_in, 0).label("stock_in"), func.coalesce(tx.c.stock_out, 0).label("stock_out"))
                .select_from(Camera).join(Device, Device.id == Camera.device_id)
                .outerjoin(det, det.c.cid == Camera.id).outerjoin(tx, tx.c.cid == Camera.id)
                .where(Camera.tenant_id == t, Camera.deleted_at.is_(None)))
        if f.camera_id:
            stmt = stmt.where(Camera.id == f.camera_id)
        return stmt
    if kind in ("date_wise", "time_wise"):
        bucket = (cast(StockTransaction.created_at, Date) if kind == "date_wise"
                  else extract("hour", StockTransaction.created_at))
        label = "date" if kind == "date_wise" else "hour_utc"
        stmt = (select(bucket.label(label), func.count().label("transactions"),
                       func.coalesce(func.sum(StockTransaction.quantity).filter(StockTransaction.txn_type == "in"), 0).label("stock_in"),
                       func.coalesce(-func.sum(StockTransaction.quantity).filter(StockTransaction.txn_type == "out"), 0).label("stock_out"),
                       func.coalesce(func.sum(StockTransaction.quantity).filter(StockTransaction.txn_type == "adjustment"), 0).label("adjustments"),
                       func.count(func.distinct(StockTransaction.product_id)).label("products"))
                .join(Product, Product.id == StockTransaction.product_id)
                .where(StockTransaction.tenant_id == t, *f.dates(StockTransaction.created_at), *f.product(Product)))
        if f.camera_id:
            stmt = stmt.where(StockTransaction.camera_id == f.camera_id)
        if f.user_id:
            stmt = stmt.where(StockTransaction.user_id == f.user_id)
        if f.txn_type:
            stmt = stmt.where(StockTransaction.txn_type == f.txn_type)
        return stmt.group_by(bucket)
    if kind == "user_activity":
        stmt = (select(AuditLog.created_at.label("date_time"), User.full_name.label("user"), User.username.label("username"),
                       AuditLog.action.label("action"), AuditLog.entity.label("entity"), AuditLog.entity_id.label("entity_id"),
                       AuditLog.ip_address.label("ip"))
                .outerjoin(User, User.id == AuditLog.user_id)
                .where(AuditLog.tenant_id == t, *f.dates(AuditLog.created_at)))
        if f.user_id:
            stmt = stmt.where(AuditLog.user_id == f.user_id)
        return stmt
    if kind == "ai_accuracy":
        day = cast(ObjectDetection.created_at, Date)
        stmt = (select(day.label("date"), ObjectDetection.provider_key.label("provider"),
                       ObjectDetection.model_version.label("model_version"), func.count().label("detections"),
                       func.count().filter(ObjectDetection.status == "identified").label("identified"),
                       func.count().filter(ObjectDetection.status == "review").label("needs_review"),
                       func.count().filter(ObjectDetection.status == "unknown").label("unknown"),
                       func.count().filter(ObjectDetection.reviewed.is_(True)).label("confirmed_correct"),
                       func.count().filter(ObjectDetection.reviewed.is_(False)).label("confirmed_wrong"),
                       func.round(cast(func.avg(ObjectDetection.confidence) * 100, __import__("sqlalchemy").Numeric), 1).label("avg_confidence_pct"))
                .where(ObjectDetection.tenant_id == t, *f.dates(ObjectDetection.created_at)))
        if f.camera_id:
            stmt = stmt.where(ObjectDetection.camera_id == f.camera_id)
        return stmt.group_by(day, ObjectDetection.provider_key, ObjectDetection.model_version)
    if kind == "device_connection":
        stmt = (select(DeviceConnection.created_at.label("date_time"), Device.code.label("device"), Device.name.label("name"),
                       Device.device_type.label("type"), DeviceConnection.event.label("event"),
                       DeviceConnection.message.label("message"), User.full_name.label("user"))
                .join(Device, Device.id == DeviceConnection.device_id).outerjoin(User, User.id == DeviceConnection.user_id)
                .where(DeviceConnection.tenant_id == t, *f.dates(DeviceConnection.created_at)))
        if f.status:
            stmt = stmt.where(DeviceConnection.event == f.status)
        return stmt
    raise HTTPException(404, "Unknown report")


def run(ctx: Ctx, kind: str, f: F, q: str | None, sort: str | None, desc: bool, page: int, page_size: int):
    if kind not in REPORTS:
        raise HTTPException(404, "Unknown report")
    sub = build(kind, ctx.tenant_id, f).subquery()
    cols = [c.name for c in sub.c]
    stmt = select(sub)
    if q:
        conds = [cast(sub.c[c], String).ilike(f"%{q}%") for c in cols]
        from sqlalchemy import or_
        stmt = stmt.where(or_(*conds))
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    sort_col = sort if sort in cols else cols[0]
    order = sub.c[sort_col].desc().nulls_last() if desc else sub.c[sort_col].asc().nulls_last()
    stmt = stmt.order_by(order)
    if page_size:
        stmt = stmt.offset((max(page, 1) - 1) * page_size).limit(page_size)
    rows = [dict(r._mapping) for r in ctx.db.execute(stmt)]
    for r in rows:
        for k, v in r.items():
            if hasattr(v, "is_finite"):  # Decimal
                r[k] = float(v)
    return cols, rows, total


def filters(date_from: date | None = None, date_to: date | None = None, product_id: uuid.UUID | None = None,
            sku: str | None = None, category_id: uuid.UUID | None = None, subcategory_id: uuid.UUID | None = None,
            camera_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None, txn_type: str | None = None,
            status: str | None = None) -> F:
    return F(date_from, date_to, product_id, sku, category_id, subcategory_id, camera_id, user_id, txn_type, status)


@router.get("")
def list_reports(ctx: Ctx = Depends(require("reports.view"))):
    return [{"key": k, "title": v} for k, v in REPORTS.items()]


@router.get("/{kind}")
def report(kind: str, f: F = Depends(filters), q: str | None = None, sort: str | None = None, desc: bool = True,
           page: int = 1, page_size: int = Query(50, ge=1, le=1000), ctx: Ctx = Depends(require("reports.view"))):
    cols, rows, total = run(ctx, kind, f, q, sort, desc, page, page_size)
    return {"title": REPORTS[kind], "columns": cols, "rows": rows, "total": total, "page": page, "page_size": page_size}


def _fmt(v):
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float):
        return round(v, 3)
    return "" if v is None else v


@router.get("/{kind}/export")
def export(kind: str, format: str = Query(pattern="^(xlsx|pdf)$"), f: F = Depends(filters), q: str | None = None,
           sort: str | None = None, desc: bool = True, ctx: Ctx = Depends(require("reports.export"))):
    cols, rows, total = run(ctx, kind, f, q, sort, desc, 1, 50000)
    title = REPORTS[kind]
    audit(ctx.db, ctx, "report.exported", "report", kind, format=format, rows=len(rows))
    ctx.db.commit()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    headers = [c.replace("_", " ").title() for c in cols]
    if format == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = title[:31]
        ws.append([title])
        ws["A1"].font = Font(bold=True, size=14)
        ws.append([f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC  |  {total} rows"])
        ws.append([])
        ws.append(headers)
        for cell in ws[4]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1E3A8A")
        for r in rows:
            ws.append([_fmt(r[c]) if not isinstance(r[c], (uuid.UUID,)) else str(r[c]) for c in cols])
        for i, h in enumerate(headers, 1):
            ws.column_dimensions[ws.cell(4, i).column_letter].width = max(12, min(40, len(h) + 4))
        buf = io.BytesIO()
        wb.save(buf)
        return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{kind}-{stamp}.xlsx"'})
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    ss = getSampleStyleSheet()
    small = ss["BodyText"].clone("small", fontSize=7, leading=8)
    data = [[Paragraph(f"<b>{h}</b>", small) for h in headers]]
    for r in rows[:5000]:
        data.append([Paragraph(str(_fmt(r[c]))[:80], small) for c in cols])
    tbl = Table(data, repeatRows=1)
    tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                             ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                             ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                             ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")])]))
    note = f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC | {total} rows"
    if len(rows) > 5000:
        note += " | PDF shows the first 5,000 rows; use Excel for the full export"
    doc.build([Paragraph(title, ss["Title"]), Paragraph(note, ss["BodyText"]), Spacer(1, 8), tbl])
    return Response(buf.getvalue(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{kind}-{stamp}.pdf"'})
