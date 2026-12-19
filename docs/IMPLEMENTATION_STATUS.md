# Implementation Status

Legend: **Implemented** = built and tested here. **Needs credentials/hardware** = code is built but
could not be tested without your accounts or devices. **Pending** = not built yet.

## Implemented and tested
| Area | Notes |
|---|---|
| Login, logout, forgot/reset/change password, profile, lockout, rate limit | Automated tests |
| Super Admin: companies, suspend, admins, password reset, subscriptions, limits, usage | Automated tests |
| Roles and permissions per module, server-side checks | Automated tests |
| Tenant isolation (API checks + PostgreSQL row-level security) | Tested via API and raw SQL |
| Products, multiple images, duplicate/invalid upload rejection, categories, subcategories | Automated + browser tests |
| Train Object popup (camera / upload, confirmation dialog) | Browser test with fake camera |
| QR auto-generation, download, print, regenerate with password, QR/barcode lookup | Automated tests |
| AI training pipeline, states, retry, model versions, accuracy | Automated tests |
| OpenCV local provider: recognises trained products, rejects unknown items | 11+/12 unseen views correct in tests |
| YOLO provider (YOLOv8n) and switching provider without touching business data | Automated test |
| Live monitoring with browser cameras; stock counted once per object | Automated test |
| Multiple cameras independently | Automated test |
| Tracking, line crossing, cooldown, minimum duration, zones, ignore zones, review queue | 11 unit tests |
| Unknown objects: save, assign, create product, train, ignore, delete | Automated test |
| Stock ledger: immutable (DB refuses edits), concurrency-safe (20 parallel posts), adjustments | Automated tests |
| Dashboard from real data only | Automated test |
| 12 reports, filters, Excel and PDF export, print | Automated test |
| Camera password encrypted, never returned by the API | Automated test |
| Audit log of critical actions | Automated test |
| Detection area editor (rectangle, polygon, lines, lock, enable) | Browser test |
| Laptop / USB camera scan station: count once per presentation, Stock In/Out/Review switch, beep | 6 unit tests, API test, browser test with a simulated webcam video (A shown twice, B once → +2/+1 exactly), same test on the Docker build |
| One-click start on Windows / Mac with Docker Desktop (secure keys generated automatically) | Scripts run here against the Docker build |
| Worker recovery: stream reconnects, orphaned jobs re-queued, heartbeat | Code + manual check |
| Several workers with cameras split between them (sharding), worker status banner | Unit test + 2-worker run |
| Training dataset export for Google Product Search and AWS Custom Labels | Automated test |
| Low-stock email alerts to company admins (once per crossing, can be turned off) | Automated test |

## Built, needs your credentials or hardware to verify
| Area | What is needed |
|---|---|
| RTSP / ONVIF / MJPEG / snapshot CCTV, NVR, DVR | A real camera on a reachable network |
| ONVIF and network discovery | Run on the same network as the cameras |
| Device Gateway agent | A computer at the site |
| Android / iPhone browser camera | HTTPS deployment (works on `localhost` for laptops) |
| USB / Bluetooth scanners (keyboard mode) | A scanner (logic tested with typed codes) |
| Google Cloud Vision adapter | Google Cloud project, API key, Product Search product set |
| AWS Rekognition adapter | AWS account, IAM keys, Custom Labels model |
| SMTP email (password reset) | Mail server credentials |
| S3 storage | Bucket and AWS credentials |
| Production server with HTTPS | A server and domain (Docker images build and run here) |
| Start scripts on a real Windows PC / Mac | Tested on Linux with the same commands |

## Pending (not built yet)
| Area | Notes |
|---|---|
| Uploading the training dataset straight into your Google/AWS bucket | Today: download the zip and upload it (steps included) |
| Custom YOLO detector fine-tuning | Needs labelled boxes and a GPU |
| Direct Web Bluetooth (GATT) scanner connection | Keyboard-mode scanners work now |
| Installable mobile app for background camera use | Browsers cannot use the camera in the background |
| Payment gateway for subscriptions | Plans and limits are set manually by Super Admin |
| Push / SMS / WhatsApp notifications | Email and console notifier exist; adapter interface ready |
| Kubernetes / multi-server templates | Docker Compose provided |

## Simulated
Nothing is simulated in the product. Test suites use synthetic product images and a fake camera
stream to exercise the real pipeline.
