# Desktop WebRTC

Consent-first Windows desktop streaming to a browser over a direct WebRTC connection. The FastAPI
service authenticates peers and relays SDP/ICE signaling; desktop video and control data do not pass
through the signaling server.

## MVP status

The repository includes a signed-token signaling service, one-host/one-viewer rooms, Windows screen
capture, an `aiortc` host peer, a browser viewer, and an allowlisted control protocol. The host starts
with remote input disabled and requires an interactive operator to enable it for each run. Unit and
local signaling tests run cross-platform; real capture, PyAutoGUI input, TURN traversal, and Windows
10/11 packaging still require verification on supported Windows desktop hardware.

## Requirements

- Windows 10/11 x64 for the desktop host, Python 3.11 or 3.12, and an interactive logged-in desktop.
- A modern browser with WebRTC support for the viewer.
- A Windows graphical session. The MVP cannot control lock screens, UAC-secured desktops, or Windows
  services and only captures the primary monitor.
- A signaling server reachable by the host and viewer. Keep it on loopback for local development;
  non-local use requires HTTPS/WSS termination, firewall rules, and appropriately scoped TURN
  credentials.

Screen capture and input run in the interactive user's session. Windows display scaling is handled
by enabling per-monitor DPI awareness and mapping normalized coordinates to the captured
primary-screen dimensions; verify the mapping on each supported DPI scale. PyAutoGUI's fail-safe
remains enabled.

## Install on Windows

From PowerShell at the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e ".[host,test]"
```

The host and viewer need the same `ICE_SERVERS` configuration. For a local LAN test, an empty ICE
server list can work when peers can reach each other directly. For NAT traversal, configure STUN and
a TURN service. TURN usernames and credentials must be scoped and short-lived; the signaling server
returns the configured ICE entries only after a peer has authenticated. Do not put long-lived TURN
credentials in a publicly reachable server configuration.

## Run a local session

Open a PowerShell terminal for the signaling server, generate a signing key, and start the service:

```powershell
$env:SIGNALING_SECRET = (& python -c "import secrets; print(secrets.token_urlsafe(32))").Trim()
desktop-webrtc-server
```

Keep the signing key private. In another terminal, activate the same environment and issue separate
short-lived credentials for the host and viewer. Pass each token to its intended user over a trusted
channel; do not copy the displayed viewer token into shared logs. Tokens are scoped to one room and
one role and expire after 15 minutes by default.

```powershell
$env:SIGNALING_SECRET = "<same signing key, transferred securely>"
$hostToken = python -m desktop_webrtc.server.auth --room living-room --role host
$viewerToken = python -m desktop_webrtc.server.auth --room living-room --role viewer
Write-Output $viewerToken
$env:HOST_TOKEN = $hostToken
$env:SERVER_URL = "ws://127.0.0.1:8000"
desktop-webrtc-host
```

The host must run in an interactive terminal. Its console accepts `enable`, `disable`, `status`, and
`quit`. Streaming does not grant input control: the operator must type `enable` after reviewing the
active session. `disable` immediately stops control and releases held keys/buttons; `quit` disconnects
the host. Control is disabled automatically when the data channel closes.

Open `http://127.0.0.1:8000` in a browser and paste the viewer token. The token is sent in the first
WebSocket message, not placed in the URL or persisted by the page. Use `https://`/`wss://` behind a
TLS reverse proxy for any non-loopback deployment. Configure `WEB_ALLOWED_ORIGINS` to the exact
viewer origins, bind with `SERVER_HOST=0.0.0.0` only when needed, and permit only the required
signaling, STUN, and TURN traffic through Windows Firewall.
The viewer retries a lost signaling connection with backoff while its token remains valid; use
Disconnect to stop retries explicitly.

The MVP has no account-management or public token-issuance endpoint. Only an operator holding the
signing key can issue tokens. The server rejects duplicate hosts/viewers, unknown targets, and
cross-room relays. Signaling and host control actions are logged without logging tokens or SDP.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `SIGNALING_SECRET` | required by server | HMAC key; at least 32 UTF-8 bytes |
| `SERVER_HOST` | `127.0.0.1` | Signaling bind address |
| `SERVER_PORT` | `8000` | Signaling HTTP/WebSocket port |
| `SERVER_URL` | `ws://127.0.0.1:8000` | Host signaling origin; host app adds `/ws` |
| `HOST_TOKEN` | required by host | Short-lived host token, kept out of command-line arguments |
| `ICE_SERVERS` | `[]` | JSON array of WebRTC ICE server objects |
| `WEB_ALLOWED_ORIGINS` | localhost origins | Comma-separated exact browser origins |
| `HOST_FPS` | `20` | Capture frame rate, from 1 to 60 |
| `MAX_CONTROL_EVENTS_PER_SECOND` | `60` | Host-side input event limit |
| `LOG_LEVEL` | `INFO` | Python logging level |

Example ICE configuration (use short-lived TURN credentials in real deployments):

```powershell
$env:ICE_SERVERS = '[{"urls":"stun:stun.example.net:3478"},{"urls":"turn:turn.example.net:3478","username":"temporary-user","credential":"temporary-secret"}]'
```

## Development and validation

```powershell
ruff check src tests
pytest
python -m compileall -q src tests
python -m pip install --upgrade build
python -m build
```

To build a console host executable on Windows, install a pinned PyInstaller release and build the
entry script. Keep the console because it is the host's visible consent and emergency-disable UI:

```powershell
python -m pip install pyinstaller
python -m PyInstaller --console --name desktop-webrtc-host --hidden-import mss scripts/windows_host.py
```

To publish a Windows release, open **Actions → Build and publish release → Run workflow**, then enter
an existing version tag such as `v0.1.0`. The workflow builds that tag and attaches
`desktop-webrtc-host-windows-x64.zip` (the executable and its runtime files) to its GitHub Release.

Test the executable on Windows 10 and 11 before distribution. The build is not code-signed; review
SmartScreen behavior and sign published binaries with the organization's trusted code-signing
certificate. Never run this interactive host as a Windows service.

No automated test moves a real mouse or types into a real desktop. Browser cross-browser coverage,
Windows DPI/display validation, NAT/TURN tests, and a 10-minute soak test remain release checks.
