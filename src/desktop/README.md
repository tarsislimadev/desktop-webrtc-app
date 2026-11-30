# Desktop Client

`app.py` is a minimal [Socket.IO](https://socket.io/) client that connects to the
remote-desktop server and exchanges messages over a persistent connection.

## Overview

The script uses `socketio.AsyncClient` (the asyncio-based client) to:

1. Open a connection to the server at `http://localhost:5000`.
2. Keep that connection alive until the process is interrupted.
3. React to three server events: `connect`, `my_message`, and `disconnect`.

## Code walkthrough

```python
import asyncio
import socketio

sio = socketio.AsyncClient()
```

Creates a single asynchronous Socket.IO client instance, `sio`. All event
handlers and the connection lifecycle are bound to this object.

```python
@sio.event
async def connect():
  print('connection established')
```

Fired automatically once the handshake with the server succeeds. The
`@sio.event` decorator registers the function as a handler for the event whose
name matches the function name (`connect`).

```python
@sio.event
async def my_message(data):
  print('message received with ', data)
  await sio.emit('my response', {'response': 'my response'})
```

Handles the custom `my_message` event. It prints the payload and immediately
emits a `my response` event back to the server with a fixed dictionary payload.
`await` is required because `emit` is a coroutine on the async client.

```python
@sio.event
async def disconnect():
  print('disconnected from server')
```

Fired when the connection to the server is closed, whether by the client, the
server, or a network failure.

```python
async def main():
  await sio.connect('http://localhost:5000')
  await sio.wait()
```

`main()` is the entry coroutine. `sio.connect(...)` performs the handshake and
blocks until it completes; `sio.wait()` then suspends the coroutine
indefinitely, keeping the client connected and processing incoming events.

```python
if __name__ == '__main__':
  asyncio.run(main())
```

Standard entry point: `asyncio.run` creates the event loop, runs `main()`, and
shuts the loop down when `main()` returns (i.e. when the client disconnects or
the process is interrupted with `Ctrl+C`).

## Event flow

```
server  --- connect -------->  client prints "connection established"
server  --- my_message --->  client prints payload, emits "my response"
server  --- disconnect ---->  client prints "disconnected from server"
```

## Running

The client expects the server to be listening on `http://localhost:5000`
(see `../server/app.py`). Install dependencies and run:

```bash
pip install "python-socketio[asyncio]"
python app.py
```

## Notes

- The client only handles events the server chooses to emit; it does not send
  `my_message` itself, it only responds to it.
- There is no reconnect logic: if the connection drops, the process exits after
  the `disconnect` handler runs.
- The URL is hard-coded, so change it in `main()` to target a different host or
  port.