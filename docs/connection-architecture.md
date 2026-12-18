# Local Wi-Fi Connection Architecture

## Decision

For the first version, the mobile device and PC communicate over the same Wi-Fi network. The PC hosts a local connection service; the mobile app connects to that service. The PC remains responsible for translating authorized input events into operating-system keyboard and mouse input.

## Pairing and connection flow

1. The PC app starts its service on a private local-network interface and displays a QR code containing the connection address and a short-lived pairing secret.
2. The mobile app scans the QR code and establishes an encrypted connection to that address.
3. The PC shows a pairing request for the user to approve or reject.
4. On approval, the PC associates the mobile device with the session. The pairing secret expires and must not be reused as a permanent credential.
5. While connected, the phone sends typed text, key actions, pointer movement, clicks, and scroll events.
6. The PC validates each event and uses supported operating-system APIs to apply it.
7. Either app can end the session. The PC can revoke a paired device or stop accepting connections at any time.

## Security boundaries

- Accept connections only on private local-network interfaces; do not expose the service to the public internet.
- Encrypt the mobile-to-PC connection and authenticate pairing. The final protocol must verify the PC endpoint rather than silently trusting any certificate presented on the network.
- Require approval on the PC before accepting input from a new device.
- Accept input only from a device paired to the active session.
- Expire pairing secrets and do not log typed text or key contents.
- Provide a visible connected state, a PC-side stop control, and a way to revoke paired devices.
- Treat firewall permission as limited to private networks; never instruct users to enable public-network access or router port forwarding.
- Validate message types, sizes, and rates on the PC before passing input to the operating system.

## Initial scope

- Discover or scan to connect devices on the same Wi-Fi network.
- Pair one mobile device with explicit PC approval.
- Provide basic touchpad, click, scroll, and keyboard input.
- Disconnect and revoke the mobile pairing from the PC.

Remote access outside the local network, multiple simultaneously controlling devices, file transfer, clipboard synchronization, and unattended pairing are out of scope for the initial version.

## Project boundaries

- `mobile/` owns QR scanning, pairing UI, touchpad gestures, and keyboard interaction.
- `server/` owns the local encrypted connection, session pairing, and input-event validation.
- `desktop/` owns service lifecycle, user approval, connection visibility, and OS-specific input integration.
- `tests/` covers connection, pairing, input validation, and disconnection behavior.

This document records the intended design; it does not mean these features have been implemented.
