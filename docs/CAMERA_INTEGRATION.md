# Camera Integration

Every connection type has its own adapter (`backend/app/adapters/cameras/`). Capture, stock and
reporting code only see frames, so new camera types can be added without touching them.

| Connection type | Used for | Who connects | Status |
|---|---|---|---|
| `rtsp` | CCTV, IP, Wi-Fi cameras, NVR/DVR channels | Worker pulls the stream | Implemented |
| `onvif` | ONVIF cameras/NVRs (stream URL resolved automatically) | Worker | Implemented (WS-Discovery + GetStreamUri) |
| `http_mjpeg` | MJPEG cameras | Worker | Implemented |
| `http_snapshot` | Cameras with a JPEG snapshot URL | Worker polls | Implemented |
| `browser` | Laptop webcam, USB camera, Android/iPhone camera in the browser | Browser pushes frames | Implemented, tested |
| `gateway` | Cameras on a private LAN the server cannot reach | On-site Device Gateway pushes frames | Implemented |

## NVR / DVR

Each NVR/DVR channel is registered as one camera with `rtsp` and a channel number. Common URL patterns
(enter the path in *RTSP URL* if yours differs):

| Brand | Path |
|---|---|
| Hikvision | `/Streaming/Channels/101` (channel 1 main), `/Streaming/Channels/102` (sub) |
| Dahua / CP Plus | `/cam/realmonitor?channel=1&subtype=0` |
| Generic ONVIF | Leave blank and use connection type ONVIF |

Use the **sub-stream** (lower resolution) for AI; it is faster and accuracy is usually the same.

## Credentials

Camera usernames/passwords are encrypted (Fernet, `ENCRYPTION_KEY`) in `camera_credentials`.
APIs return only `has_password: true`; connection URLs in logs are redacted.

## Two ways a camera can count

| Mode | Use for | How it counts |
|---|---|---|
| **Scan station** | Laptop webcam, USB or phone camera at a counter | A product held inside the on-screen box is counted once after it is confidently identified for `min_frames` frames / `min_detection_seconds`. It must leave the box for `scan_release_frames` frames before it can count again; `scan_cooldown_seconds` blocks very fast repeats. Movement comes from the tile's Stock In / Stock Out / Review switch. Low-confidence matches are shown as "Not sure" and never counted. |
| **Monitoring** | CCTV over a doorway, shelf, conveyor | Tracking, zones and lines below. |

New laptop/USB/phone cameras default to scan station; CCTV/IP/NVR/DVR default to monitoring. Change it in the
camera form (*How this camera counts stock*).

## Counting logic for monitoring (duplicate prevention)

- **Tracking IDs:** detections are linked frame-to-frame (box overlap, then centre distance).
- **Identity voting:** a track's SKU is the majority over its frames, not a single frame.
- **Minimum duration / frames:** a track must be seen long enough before it counts.
- **Line crossing:** with entry/exit lines, a track counts when it crosses the line, in the configured direction.
- **Zone mode:** without lines, a track counts once when it appears in the counting zone.
- **Cooldown:** the same SKU on the same camera cannot count again within N seconds.
- **Ignore zones** are never processed.
- **Uncertain direction or confidence** goes to *Stock → Reviews* for a person to approve.

All values are set per company (Stock Calculation rules) and can be overridden per camera.

## Detection areas

Device Management → camera → *Areas*: draw rectangles or polygons (counting zone, ignore zone) and
lines (entry, exit). Areas can be locked, unlocked, enabled and disabled. Coordinates are stored as
fractions of the frame so they survive resolution changes.

## Browser and phone cameras

The browser asks permission and opens the camera with `getUserMedia`. This requires **HTTPS**
(or `localhost`). Monitoring stops when the tab is closed or the phone screen locks: web pages cannot
use the camera in the background. For 24/7 monitoring with a phone, keep the page open on a charger, or
use an IP camera / the Device Gateway.
