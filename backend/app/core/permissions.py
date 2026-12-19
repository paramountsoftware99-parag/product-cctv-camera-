"""Permission catalogue. Company users get permissions through roles; company admins
have every company permission; super admins have platform permissions."""

PERMISSIONS: dict[str, tuple[str, str]] = {
    "dashboard.view": ("dashboard", "View dashboard"),
    "capture.view": ("capture", "View live monitoring"),
    "capture.manage": ("capture", "Start/stop monitoring, review detections"),
    "products.view": ("products", "View products and categories"),
    "products.manage": ("products", "Create/edit/delete products, categories, images, QR"),
    "stock.view": ("stock", "View stock"),
    "stock.manage": ("stock", "Post stock in/out and scanner entries"),
    "stock.adjust": ("stock", "Post stock adjustments and corrections"),
    "training.view": ("training", "View AI training"),
    "training.manage": ("training", "Train models, configure stock rules, review unknown objects"),
    "reports.view": ("reports", "View reports"),
    "reports.export": ("reports", "Export reports"),
    "devices.view": ("devices", "View devices and cameras"),
    "devices.manage": ("devices", "Add/edit/delete devices and cameras, detection areas"),
    "users.view": ("users", "View users and roles"),
    "users.manage": ("users", "Manage users, roles and permissions"),
    "settings.view": ("settings", "View company settings"),
    "settings.manage": ("settings", "Manage company settings"),
}

ALL_COMPANY_PERMISSIONS = list(PERMISSIONS.keys())

DEFAULT_ROLES = {
    "Manager": ALL_COMPANY_PERMISSIONS,
    "Operator": ["dashboard.view", "capture.view", "capture.manage", "products.view", "stock.view", "stock.manage",
                 "devices.view", "reports.view"],
    "Viewer": [p for p in ALL_COMPANY_PERMISSIONS if p.endswith(".view")],
}
