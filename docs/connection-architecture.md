# Local Wi-Fi Connection Architecture

## Decision

The first version uses a native Android app and a Windows PC host. Both devices must be on the same private Wi-Fi network. The PC binds its WebSocket server to its active private IPv4 address, and the Android app connects directly to that address. The PC remains responsible for translating authorized input events into Windows keyboard and mouse input.

## Pairing and connection flow

1. The PC app creates a session-only TLS certificate, starts its service on a private local-network interface, and displays a QR code containing the connection address, SHA-256 certificate fingerprint, and a random 256-bit pairing secret.
2. The Android app scans the QR code and connects over `wss://`. It pins the exact certificate fingerprint from the code instead of trusting arbitrary certificates.
3. The PC shows a pairing request for the user to approve or reject.
4. On approval, the PC accepts that single mobile connection. The pairing secret expires after five minutes, is accepted only once, and is not stored for future sessions.
5. While connected, the phone sends text, supported key actions, pointer movement, clicks, and scroll events.
6. The PC validates each event and uses the Windows `SendInput` API or cursor APIs to apply it.
7. Either app can end the session. Closing the PC host also ends the session and removes its temporary certificate and private key.

## PotPlayer remote

The connected Android app provides separate mouse/keyboard and PotPlayer tabs. PotPlayer actions are sent as named WebSocket events; the PC accepts only actions in its explicit allowlist, locates a visible PotPlayer process, brings its window to the foreground, and injects the mapped hotkey. Commands are not sent when PotPlayer cannot be found or focused. The PC returns a player-specific error without ending the paired connection.

The controls cover play/pause, five-second seek, previous/next file, volume and mute, video-picture brightness, playback speed and fullscreen, video position, subtitle visibility/position/size, and audio/subtitle track menus. Track selection uses PotPlayer's native menu with up/down/select/cancel buttons on the phone. Video positioning uses Ctrl+NumPad 8/2/5.

The mappings in `server/pc_connect.py` are based on commonly used PotPlayer defaults and may differ with PotPlayer versions or customized hotkeys. Verify or adjust `POTPLAYER_SHORTCUTS` for the installed PotPlayer configuration. Brightness actions affect PotPlayer's video picture, not monitor hardware.

## Security boundaries

- Bind only to the active private IPv4 interface; do not expose the service to the public internet.
- Encrypt the mobile-to-PC connection and pin the PC's short-lived certificate fingerprint received in the QR code.
- Use a cryptographically random, 256-bit, five-minute pairing secret and constant-time secret comparison.
- Require approval on the PC before accepting input. Only one phone may connect to the active session.
- Expire the one-time pairing secret after five minutes. It cannot be reused or restored after the PC session ends.
- Do not log typed text, key contents, pairing secrets, or private-key material.
- Provide a visible connected state, a PC-side stop control, and a way to revoke paired devices.
- Restrict PotPlayer hotkeys to an explicit action allowlist and target a visible PotPlayer process instead of the currently focused application.
- Allow Windows Firewall access only on private networks; never use public-network access or router port forwarding.
- Limit WebSocket message size, rate-limit input events, and validate event types, key names, and value ranges before passing input to Windows.

## Initial scope

- Scan a QR code to connect one Android phone to the Windows PC on the same Wi-Fi network.
- Pair the phone with explicit PC approval and certificate pinning.
- Provide basic touchpad, click, scroll, and keyboard input, plus an optional PotPlayer-specific remote while connected.
- Disconnect from either device; stop the PC host to revoke the session.

Persistent device enrollment, remote access outside the local network, multiple simultaneously controlling devices, file transfer, clipboard synchronization, and unattended pairing are out of scope for the initial version. Re-pair after restarting the PC host.

## Project boundaries

- `mobile/android/` owns QR scanning, certificate pinning, connection state, touchpad gestures, and keyboard interaction.
- `server/` owns the local TLS/WebSocket connection, one-time pairing, explicit user approval, input-event validation, and Windows input injection.
- `desktop/` is reserved for a future packaged Windows application.
- `tests/` covers connection, pairing, input validation, and disconnection behavior.

The first implementation is a manually started Python host and a debug Android APK. It is an MVP and is not a signed Windows installer or production mobile release.
