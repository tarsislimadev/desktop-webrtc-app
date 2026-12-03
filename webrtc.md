# Python WebRTC

The dominant library for Python WebRTC is aiortc, a pure Python implementation built on asyncio that allows a Python process to act as a full peer (not just a signaling server) for exchanging audio, video, and data.

- aiortc: The standard choice for custom WebRTC peers, offering an API that mirrors the browser JavaScript specification with full support for media tracks, data channels, and ICE negotiation.
- wrtc (python-webrtc): A library that binds libwebrtc (Chrome’s engine) to expose W3C APIs in Python, providing native media paths and high performance.
- FastRTC: A Hugging Face library that turns any Python function into a real-time audio and video stream over WebRTC or WebSockets.

Implementation typically involves installing the library via `pip`, creating an `RTCPeerConnection`, and managing signaling (SDP offers/answers) via a separate channel like WebSockets or TCP sockets.
