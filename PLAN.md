# Remote Desktop App Plan

## Goal

Build a Python remote desktop application that:

- Captures a desktop host's screen.
- Streams the screen to a remote viewer over WebRTC.
- Accepts mouse and keyboard input from the viewer.
- Uses a signaling server for peer discovery and SDP/ICE exchange.
- Restricts control to authorized users.
- Runs on Windows desktop hosts only.

The initial implementation will use `aiortc` for the WebRTC peer connection, `PyAutoGUI` for Windows host-side mouse and keyboard control, FastAPI for signaling, and a lightweight browser UI for the viewer.

## Windows Platform Scope

- Target Windows 10 and Windows 11 x64.
- The host must run inside an interactive Windows desktop session.
- Screen capture and input will use Windows-compatible Python libraries and APIs.
- Remote Desktop Sessions, lock screens, and UAC-secured desktops are not supported by the MVP.
- Deployment, packaging, and verification commands will use PowerShell.
- Linux, macOS, and mobile hosts are outside scope.

## Proposed Architecture

```text
Browser Viewer                         Desktop Host
├── HTML/CSS/JavaScript UI             ├── FastAPI signaling client
├── WebRTC receiver                    ├── aiortc peer connection
├── Data channel sender                ├── screen capture track
└── Screen/input rendering             └── PyAutoGUI input executor

                 FastAPI Signaling Server
                 ├── Room/session management
                 ├── WebSocket signaling
                 └── Authentication and authorization
```

The viewer and host create a direct WebRTC connection. The signaling server carries offers, answers, and ICE candidates only; it does not carry desktop video or input events.

## Repository Layout

```text
desktop-webrtc-app/
├── README.md
├── PLAN.md
├── pyproject.toml
├── requirements/
│   ├── base.txt
│   ├── host.txt
│   └── viewer.txt
├── src/
│   ├── common/
│   │   ├── config.py
│   │   └── protocol.py
│   ├── server/
│   │   ├── app.py
│   │   ├── auth.py
│   │   ├── rooms.py
│   │   └── websocket.py
│   └── host/
│       ├── app.py
│       ├── peer.py
│       ├── signaling.py
│       ├── capture.py
│       └── input.py
├── web/
│   ├── index.html
│   ├── app.js
│   └── styles.css
└── tests/
    ├── test_protocol.py
    ├── test_rooms.py
    ├── test_capture.py
    ├── test_input.py
    └── test_e2e.py
```

Keep host and signaling responsibilities isolated so the host can run as a desktop process while the server remains deployable independently.

## Implementation Phases

### 1. Project Setup

- Create a Python package configuration with pinned runtime dependencies.
- Add separate dependencies for host, signaling server, and testing.
- Add lint, formatting, type-checking, and test commands.
- Add environment-based configuration for host IDs, secrets, ports, STUN/TURN servers, frame rate, and video quality.
- Add a health endpoint and structured logging.

#### Compilation and Build Instructions

Python source does not require compilation for development, but it should always be checked and built as a package before release.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e ".[host,server,test]"

# Compile all Python modules and verify syntax
python -m compileall -q src tests

# Build installable source and wheel distributions
python -m pip install --upgrade build
python -m build

# Build a standalone Windows host executable
python -m pip install pyinstaller
python -m PyInstaller --noconsole --name desktop-webrtc-host src/host/app.py
```

Run validation before packaging:

```powershell
ruff check src tests
pytest
python -m build
```

The generated Python distributions will be written to `dist/`. The standalone host executable will be written to `dist/desktop-webrtc-host/`. Install a built wheel in an isolated Windows environment before release, for example:

```powershell
py -3.12 -m venv $env:TEMP\desktop-webrtc-verify
& "$env:TEMP\desktop-webrtc-verify\Scripts\Activate.ps1"
python -m pip install (Get-Item .\dist\*.whl).FullName
```

Suggested dependencies:

- `aiortc`
- `av`
- `mss` or Windows Graphics Capture APIs for desktop capture
- `Pillow`
- `pyautogui`
- `fastapi`
- `uvicorn`
- `websockets`
- `python-socketio` and `python-engineio` are alternatives if Socket.IO is preferred
- `pytest`, `pytest-asyncio`, and `ruff`

PyAutoGUI and desktop capture require an active Windows graphical session. Document the Windows display-session limitation, screen-scaling behavior, required Python architecture, and Microsoft Visual C++ runtime dependencies.

### 2. Signaling Server

- Implement WebSocket connection and authentication.
- Require each connection to join a named room.
- Keep the server-side room roster small: host and one or more authorized viewers.
- Relay `offer`, `answer`, and `ice-candidate` messages only to the target peer.
- Reject unknown peers, duplicate roles, and unauthorized room joins.
- Implement reconnecting and peer-presence events.
- Clean up rooms and data after all peers disconnect.

The MVP signaling protocol should use JSON messages in this shape:

```json
{
  "type": "offer",
  "room": "room-id",
  "sender": "peer-id",
  "receiver": "peer-id",
  "payload": {}
}
```

Use signed short-lived room tokens rather than trusting client-provided identity. Generate room IDs from a cryptographically secure random source.

### 3. Desktop Capture

- Implement a low-latency desktop capture track.
- Use `mss` or a Windows-native capture API for screen grabbing and provide PyAutoGUI screen dimensions.
- Convert frames to `VideoFrame` objects accepted by `aiortc`.
- Default to 15-30 FPS and expose frame rate and JPEG/encoding quality in configuration.
- Capture the Windows primary screen for the MVP; add monitor selection in a later iteration.
- Measure and log frame latency, width, height, and dropped frames.
- Account for Windows DPI scaling when converting capture dimensions and coordinates.
- Return gracefully when no interactive Windows display is available instead of crashing the host.

The video implementation should use H264 when available and verify browser/aiortc codec compatibility. Fall back to VP8 for a predictable MVP.

### 4. Host WebRTC Agent

- Create an `RTCPeerConnection` from configuration.
- Add the desktop video track.
- Create a reliable ordered WebRTC data channel for control events.
- Process signaling offers/answers and ICE candidates in sequence.
- Implement ICE server configuration and TURN support.
- Implement clean close behavior for peer disconnect, process stop, and network loss.
- Track connection, ICE, and data-channel states.

### 5. Control Protocol

Use a versioned JSON data-channel protocol. Each event will contain `type`, `sequence`, and `timestamp` fields.

Initial event types:

- `mouse_move`: normalized x/y coordinates
- `mouse_down`: button
- `mouse_up`: button
- `mouse_click`: button and optional click count
- `mouse_scroll`: horizontal and vertical delta
- `key_down`: browser key name
- `key_up`: browser key name
- `key_press`: key name
- `clipboard_get` and `clipboard_set`

The host should translate normalized coordinates into host-screen coordinates using the current monitor dimensions. Validate coordinates and event sizes before invoking PyAutoGUI.

Browser key names must be mapped through an explicit allowlist. Do not forward arbitrary shell commands or arbitrary text execution APIs.

Limit input actions per second and ignore stale or out-of-order events. Keep PyAutoGUI's fail-safe enabled initially. Add a host-side disable/enable control that stops input immediately.

### 6. Browser Viewer

- Build a basic responsive viewer page.
- Authenticate and join a room.
- Create an offer and exchange SDP/ICE through WebSockets.
- Render incoming video in a `<video>` element.
- Create and own the control data channel.
- Scale pointer coordinates into normalized `(0..1)` coordinates.
- Handle mouse, wheel, and keyboard events only while the viewer is connected and control is enabled.
- Add reconnect and clear error states.
- Add FPS and connection-state indicators for diagnostics.

Browser clipboard access should be implemented only with explicit user gestures and HTTPS/secure context support.

### 7. Security and Safety

Remote control is sensitive. The MVP must include the following controls:

- Strong authentication for host and viewer.
- Short-lived, scoped room tokens.
- Host consent before control is enabled.
- Host-visible session status and disconnect control.
- Data-channel origin and message validation.
- HTTPS/WSS in non-local deployments.
- TURN credentials that are scoped and short-lived.
- Rate limiting for signaling and control messages.
- Audit logs for joins, control activation, and disconnects.
- No plaintext room secrets in URLs or logs.
- No password, credential, or secret collection through the control protocol.

Disable remote control by default. Do not expose the host to unauthenticated users.

For Windows host builds, also:

- Provide Windows Defender SmartScreen and code-signing guidance.
- Require explicit host consent before enabling PyAutoGUI input.
- Warn users that elevated and secure desktops cannot be controlled.
- Prevent the host executable from being launched as a Windows service unless control is intentionally supported.
- Document Windows Firewall rules for signaling, host discovery, STUN, and TURN ports.

## Testing Strategy

### Unit Tests

- Validate signaling message parsing and room membership.
- Verify protocol schema, limits, coordinate conversion, and key allowlisting.
- Test capture frame generation with synthetic images.
- Test input validation without invoking real PyAutoGUI actions.
- Test reconnection state transitions.

### Integration Tests

- Run a local FastAPI signaling server.
- Connect one synthetic host peer and one browser or aiortc viewer peer.
- Verify offer/answer/ICE exchange and data-channel delivery.
- Verify a PyAutoGUI mock receives the expected host-screen coordinates.
- Verify one peer cannot join another room or impersonate a peer.

### Browser and Network Tests

- Test viewer behavior in Chromium and Firefox.
- Test the host on Windows 10 and Windows 11.
- Test over localhost, LAN, STUN, and TURN.
- Test network loss, reconnects, ICE restart, and host/viewer disconnect.
- Run 10-minute soak tests and track CPU, memory, frame loss, and latency.
- Test common Windows display scales, multiple monitor configurations, and DPI scaling.

No test should move the real mouse or type real keyboard input unless explicitly run in an isolated graphical test environment.

## Delivery Milestones

1. **Foundation:** package setup, configuration, protocol types, tests.
2. **Signaling:** authenticated room server and WebSocket relay.
3. **Host streaming:** capture track plus aiortc peer connection.
4. **Viewer:** browser WebRTC receiver and basic connection UI.
5. **Remote control:** validated data channel and PyAutoGUI input.
6. **Hardening:** TURN, consent, audit logs, reconnect, and rate limits.
7. **Release:** Windows setup documentation, Windows package/executable smoke test, code-signing checklist, and release checklist.

## Verification Checklist

- Two peers connect through signaling and establish a direct WebRTC stream.
- Browser receives desktop frames with acceptable latency.
- Mouse movement and click events map correctly across viewport sizes.
- Keyboard events use the allowlist and do not execute commands.
- Host can immediately disable control.
- Reconnect and disconnect do not leave stale rooms or peers.
- Unauthorized peers are rejected.
- Capture and control remain stable in a 10-minute soak test.
- README includes Windows installation and operational instructions.
- Host executable and source package have been smoke-tested on Windows 10 and Windows 11.

## MVP Scope

Included:

- One host and one viewer per room.
- Primary monitor capture.
- Screen streaming.
- Mouse movement, click, scroll, and limited keyboard control.
- Local development with self-hosted signaling.
- Host-side consent and disconnect.

Deferred:

- Multi-monitor support.
- Clipboard synchronization.
- File transfer.
- Audio streaming.
- Mobile viewer support.
- Recording.
- Cloud deployment and multi-user administration.
- Native desktop viewer UI.
