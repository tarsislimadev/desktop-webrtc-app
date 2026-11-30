# Remote Desktop Server

## Overview

`app.py` is a minimal Flask + Flask-SocketIO web server for the remote-desktop project. It exposes a REST root endpoint and a SocketIO namespace for tracking real-time client connections.

## Files

- `app.py` — The Flask application entry point.

## Application structure

### Flask app

```python
app = Flask(__name__)
socketio = SocketIO(app)
```

A single Flask application instance is created, then wrapped by `SocketIO` to enable WebSocket-based real-time communication.

### Connection registry

```python
connections = []
```

An in-memory list storing the SocketIO session IDs (`sid`) of currently connected clients.

## Endpoints

### `GET /`

Route handler `main()`.

Returns a JSON object identifying the service:

```json
{ "remote-desktop": "v0.1.0" }
```

## SocketIO events

### `*` (catch-all)

Handler `any_event(event, sid, data)`.

Fires for every SocketIO event received. Logs the session ID and event payload:

```
any event: <sid>; data: <data>
```

### `connect`

Handler `connect(sid, environ, auth)`.

Fires when a client connects. Appends the session ID to the `connections` registry and logs the connection:

```
connect <sid> <auth>
```

### `disconnect`

Handler `disconnect(sid, reason)`.

Fires when a client disconnects. Removes the session ID from the `connections` registry and logs the disconnection:

```
disconnect <sid> <reason>
```

## Requirements

- `flask`
- `flask-socketio`

Install via:

```bash
pip install flask flask-socketio
```

## Running

```bash
python app.py
```

## Notes

- Connection state is held in memory only; it does not survive a server restart.
- There is no authentication, authorization, TLS, or message handling beyond logging in this version.