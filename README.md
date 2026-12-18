# PC Connect

PC Connect is a project for connecting a mobile device to a computer and using the phone as a keyboard or mouse.

## Connection approach

The first version will use Wi-Fi on the same local network:

1. The PC app starts a local connection service and displays a QR code for pairing.
2. The mobile app scans the code and requests a connection.
3. The user approves pairing on the PC.
4. The phone sends keyboard and mouse events to the PC over an encrypted connection.
5. The PC app translates approved events into operating-system input.

Pairing, encryption, and network boundaries are described in [docs/connection-architecture.md](docs/connection-architecture.md).

## Project layout

- `desktop/` - Computer-side application and operating-system input integration.
- `mobile/` - Mobile-side pairing, touchpad, and keyboard interface.
- `server/` - Local Wi-Fi connection service and input-event handling.
- `docs/` - Project and protocol documentation.
- `tests/` - Automated tests.

This repository currently contains only the starter structure and architecture decision. Connection and input-control functionality have not been implemented yet.
