# Device Setup (step by step, no coding)

## Laptop webcam or USB camera (scan station)
1. Open the app in Chrome, Edge or Safari on the laptop (http://localhost:8080 when you run it on the laptop).
2. Start Capture → **Use this laptop's camera** (or Device Management → *Add Camera* → *Laptop webcam* /
   *USB camera*, connection *Browser*, counting *Scan station*).
3. Press *Start* on the camera tile and allow camera access. A box appears on the picture.
4. Choose **Stock In** or **Stock Out** on the tile. Hold a trained product inside the box for about a second:
   you hear a beep and the tile shows "✓ SKU counted". Take it away before showing the next one.
   Holding it longer never counts it twice. Choose **Review** to send every scan to manual review instead.
5. Tips: good light, plain background, product filling most of the box. If the tile says "Not sure", add
   more photos of that product taken with this camera and press *Train* again.
   To move the box, draw a *Counting zone* rectangle under Device Management → camera → Detection Areas.
   If you have several cameras, pick the right one from the tile's camera list.

## Android or iPhone camera
1. On the phone, open the app's address (must be **https://**) and sign in.
2. Menu → Start Capture → *Mobile Camera*. Allow camera access.
3. Pick the camera you registered for this phone (type Android/iPhone, connection *Phone browser*), then
   *Start Monitoring*. Keep the screen on; phones stop the camera when the screen locks.
4. *Capture* and *Upload Images* on the same page add reference photos to products.

## CCTV / IP / Wi-Fi camera (reachable from the server)
1. Find the camera's IP address (router's device list, or the camera's own app).
2. Device Management → *Discover* → *Scan network* / *ONVIF discovery* to find it automatically,
   or *Add Camera* and type it in.
3. Fill in IP, port (RTSP is usually 554), username, password, and RTSP path (see CAMERA_INTEGRATION.md),
   or choose connection *ONVIF* and give the ONVIF port (often 80 or 8000).
4. *Test Connection* must show a picture. Then *Save Camera*.
5. Draw a counting zone or entry/exit lines under *Areas*, then Start Capture → *Start*.

## NVR / DVR
Register one camera per channel you want to monitor, with the NVR's IP and the channel number /
channel path. Use the NVR's username and password.

## Cameras on a private network (server in the cloud)
A cloud server cannot reach cameras inside your shop. Use the **Device Gateway**:
1. Device Management → Scanners & Gateways → *Add device* → *Device Gateway* → *Create token*. Copy it.
2. On a computer at the site (Windows, Mac or Linux with Python 3): copy the `gateway/` folder, then
   `pip install -r requirements.txt` and
   `python gateway.py --server https://your-domain --token <token>`
3. Register each camera with connection type *Through Device Gateway* and its local IP/RTSP details.
   The gateway picks the list up within 30 seconds and streams only the cameras that are monitoring.

## Barcode / QR scanners (USB or Bluetooth)
Most handheld scanners act like a keyboard. Pair a Bluetooth scanner with the computer/phone in its
system Bluetooth settings (keyboard/HID mode), or plug in the USB scanner. Then go to
Stock Management → *Stock Entry*, click in the scan box and scan: the product is found by its QR or
barcode. Register the scanner in Device Management to track it in reports (optional).
The phone/laptop camera can also scan codes with the *Scan with camera* button (Chrome/Edge/Android).

## Limits you should know
- Browsers only allow camera use on HTTPS and with the user's permission.
- Network discovery only finds devices on the same network as the server (or gateway).
- Direct Bluetooth (GATT) scanner connection from the browser is not implemented; keyboard mode works with almost all scanners.
- Not every camera brand supports ONVIF; RTSP works with nearly all CCTV.
