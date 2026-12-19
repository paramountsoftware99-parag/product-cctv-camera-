# API Documentation

Base path `/api/v1`. Interactive OpenAPI docs: **`/api/docs`** (always up to date).
Authentication: `POST /auth/login` sets an httpOnly cookie (`ss_session`) and also returns a bearer
token for non-browser clients (`Authorization: Bearer …`). Device Gateway calls use `X-Device-Token`.
Errors: `{"detail": "..."}` with HTTP 400/401/402 (plan limit)/403/404/409/422/429.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/login`, `POST /auth/logout`, `GET/PUT /auth/me`, `POST /auth/change-password`, `POST /auth/forgot-password`, `POST /auth/reset-password` |
| Super Admin | `GET/POST /platform/tenants`, `GET/PUT /platform/tenants/{id}`, `POST /platform/tenants/{id}/status?status=`, `DELETE /platform/tenants/{id}?confirm_name=`, `PUT /platform/tenants/{id}/subscription`, `POST /platform/tenants/{id}/admins`, `POST /platform/users/{id}/reset-password`, `POST /platform/users/{id}/active?active=`, `GET /platform/overview`, `GET /platform/audit-logs` |
| Technology | `GET /technology/providers`, `PUT /technology/providers/{id}`, `POST /technology/providers/{id}/test`, `POST /technology/providers/{id}/make-default`, `GET /technology/providers/{id}/history`, `POST /technology/history/{id}/rollback`, `GET /technology/worker-status` |
| Users & roles | `GET /permissions`, `GET/POST /users`, `PUT/DELETE /users/{id}`, `POST /users/{id}/reset-password`, `GET/POST /roles`, `PUT/DELETE /roles/{id}` |
| Company | `GET/PUT /company`, `GET /company/audit-logs` |
| Catalogue | `GET/POST /categories`, `PUT/DELETE /categories/{id}`, `POST /subcategories`, `PUT/DELETE /subcategories/{id}` |
| Products | `GET /products?page&page_size(≤500, default 120)&q&category_id&subcategory_id&training_status`, `POST /products`, `GET/PUT/DELETE /products/{id}`, `POST /products/{id}/images` (multipart `files[]`, `source`), `DELETE /products/{id}/images/{iid}`, `POST /products/{id}/images/{iid}/primary`, `GET /products/{id}/qr.png`, `POST /products/{id}/qr/regenerate` (password + reason) |
| Stock | `GET /stock/balances`, `GET /stock/by-category`, `GET /stock/by-camera`, `GET/POST /stock/transactions`, `POST /stock/transactions/{id}/reverse`, `POST /stock/scan`, `GET /stock/lookup?code=`, `GET /stock/reviews?status=`, `POST /stock/reviews/{id}` |
| AI training | `GET /ai/status`, `POST /ai/train`, `GET /ai/jobs`, `GET /ai/jobs/{id}`, `POST /ai/jobs/{id}/retry`, `GET /ai/models`, `POST /ai/models/{id}/activate`, `POST /ai/identify` (multipart), `GET/PUT /ai/stock-rules`, `GET /ai/unknown-objects`, `POST /ai/unknown-objects/{id}/assign`, `POST /ai/unknown-objects/{id}/create-product`, `POST /ai/unknown-objects/{id}/ignore`, `DELETE /ai/unknown-objects/{id}`, `GET /ai/datasets/export?target=google_vision (or aws_rekognition)&bucket=&prefix=&product_set_id=` (zip) |
| Cameras & devices | `GET/POST /cameras` (body field `capture_mode` = scan_station or monitoring), `GET/PUT/DELETE /cameras/{id}`, `POST /cameras/test`, `POST /cameras/{id}/test`, `GET /cameras/{id}/snapshot`, `PUT /cameras/{id}/rules`, `GET/POST /cameras/{id}/areas`, `PUT/DELETE /cameras/{id}/areas/{aid}`, `GET/POST /devices`, `PUT/DELETE /devices/{id}`, `POST /devices/{id}/connection?event=`, `POST /devices/{id}/token`, `GET /devices/connections`, `POST /devices/discover` |
| Capture | `POST /capture/cameras/{id}/start`, `POST /capture/cameras/{id}/stop`, `PUT /capture/cameras/{id}/movement` (body `movement` = in, out or review; scan station switch), `POST /capture/cameras/{id}/frame` (JPEG ≤3 MB), `GET /capture/cameras/{id}/live`, `GET /capture/recent`, `POST /detections/{id}/feedback?correct=` |
| Gateway | `GET /gateway/config`, `POST /gateway/cameras/{id}/frame` (header `X-Device-Token`) |
| Reports | `GET /reports`, `GET /reports/{kind}?date_from&date_to&product_id&sku&category_id&subcategory_id&camera_id&user_id&txn_type&status&q&sort&desc&page&page_size`, `GET /reports/{kind}/export?format=xlsx|pdf&…` |
| Dashboard | `GET /dashboard` |
| Files | `GET /files/{key}` (only the owning company) |
| Health | `GET /api/health` |

Report kinds: `identification, stock_in, stock_out, current_stock, unknown_objects, camera_wise,
date_wise, time_wise, user_activity, ai_accuracy, device_connection, stock_adjustment`.
