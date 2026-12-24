# PC Connect

Use an Android phone as a keyboard and mouse for a Windows PC over local Wi-Fi.

## Requirements

- Windows 10 or later.
- Python 3.11 or later.
- Android 8.0 (API 26) or later.
- Both devices on the same private Wi-Fi network.

## Run the PC host

In PowerShell, from the project root:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r server\requirements.txt
.\.venv\Scripts\python.exe server\pc_connect.py
```

Keep the PC Connect window open. It displays the current session's QR pairing code. After the phone connects, an **Approve / Reject** panel appears directly in that window. If the status says the pairing code was rejected or expired, restart the PC host and scan its new QR code. If Windows Firewall prompts, allow Python on **private networks only**. Never enable public-network access or router port forwarding for this app.

## Build and install the Android app

Install Android Studio and its Android SDK (API 35), then build the debug APK from PowerShell:

```powershell
cd mobile\android
.\gradlew.bat assembleDebug
```

The APK is written to `mobile\android\app\build\outputs\apk\debug\app-debug.apk`. Install it on the phone, connect both devices to the same Wi-Fi, start the PC host, and scan its QR code in PC Connect. Approve the request in the PC window.

## Controls

- Drag on the touchpad to move the PC pointer.
- Tap to left-click; use the buttons for left- and right-click.
- Drag with two fingers to scroll.
- Enter text on the phone and tap **Send text**; use the shortcut buttons for common keys.
- Open the **PotPlayer** tab while connected for playback, seeking, volume, video brightness, video/subtitle positioning and subtitle sizing controls.
- Open PotPlayer's audio or subtitle track menu from the phone, then use the track navigation buttons to choose an item on the PC.
- Use **Disconnect** on the phone or close the PC host to end the session.

The PotPlayer remote requires a visible PotPlayer window. Its hotkeys follow the commonly used PotPlayer defaults and are defined in `POTPLAYER_SHORTCUTS` in `server/pc_connect.py`; customized PotPlayer hotkeys may require changing those mappings. PotPlayer hotkeys and track menus have not been tested against every PotPlayer version or user configuration. Brightness controls PotPlayer's video picture, not the PC monitor. If PotPlayer is unavailable or Windows cannot bring it to the front, the phone reports an error while keeping the PC connection active.

The PC creates a short-lived TLS certificate for each session. The QR code pins that certificate to the Android connection. A new scan is needed after a session ends or the pairing code expires. The PC Connect window shows the connection status and asks for approval before accepting input from a phone.

After scanning, the phone displays whether it is connecting, waiting for approval, connected, or unable to pair. Approve the request in the PC Connect window before the touchpad and keyboard controls appear. If the scan was cancelled or the code could not be read, scan the QR code again.

See [docs/connection-architecture.md](docs/connection-architecture.md) for pairing, protocol, and security details.

## Project layout

- `desktop/` - Reserved for a future packaged Windows desktop application.
- `mobile/android/` - Native Android application.
- `server/` - Windows pairing window, TLS/WebSocket server, and input relay.
- `docs/` - Project and protocol documentation.
- `tests/` - PC protocol and input-validation tests.
