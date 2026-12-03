"use strict";

const state = {
  socket: null,
  pc: null,
  channel: null,
  selfId: null,
  hostId: null,
  sequence: 0,
  controlEnabled: false,
  iceServers: [],
  frames: 0,
  pressedKeys: new Set(),
  pressedButtons: new Set(),
  retryTimer: null,
  retryAttempts: 0,
  userDisconnected: false,
};

const elements = {
  token: document.querySelector("#token"),
  connect: document.querySelector("#connect"),
  disconnect: document.querySelector("#disconnect"),
  connection: document.querySelector("#connection-state"),
  control: document.querySelector("#control-state"),
  fps: document.querySelector("#fps"),
  video: document.querySelector("#screen"),
  placeholder: document.querySelector("#placeholder"),
  error: document.querySelector("#error"),
};

function setConnection(value) {
  elements.connection.textContent = value;
}

function showError(message) {
  elements.error.textContent = message;
  elements.error.hidden = !message;
}

function sendSignal(message) {
  if (!state.socket || state.socket.readyState !== WebSocket.OPEN) {
    throw new Error("Signaling connection is not open.");
  }
  state.socket.send(JSON.stringify(message));
}

function sendControl(type, data = {}) {
  if (!state.controlEnabled || !state.channel || state.channel.readyState !== "open") return;
  state.sequence += 1;
  state.channel.send(JSON.stringify({
    version: 1,
    type,
    sequence: state.sequence,
    timestamp: Date.now(),
    ...data,
  }));
}

function stopPeer() {
  state.controlEnabled = false;
  state.pressedKeys.clear();
  state.pressedButtons.clear();
  elements.control.textContent = "Control disabled by host";
  if (state.channel) {
    state.channel.close();
    state.channel = null;
  }
  if (state.pc) {
    state.pc.close();
    state.pc = null;
  }
  elements.video.srcObject = null;
  elements.placeholder.hidden = false;
  state.hostId = null;
}

function disconnect() {
  state.userDisconnected = true;
  if (state.retryTimer !== null) {
    clearTimeout(state.retryTimer);
    state.retryTimer = null;
  }
  stopPeer();
  if (state.socket) {
    const socket = state.socket;
    state.socket = null;
    socket.close();
  }
  elements.connect.disabled = false;
  elements.disconnect.disabled = true;
  elements.token.disabled = false;
  setConnection("Disconnected");
}

async function createOffer(hostId) {
  if (state.pc || !state.socket || state.socket.readyState !== WebSocket.OPEN) return;
  state.hostId = hostId;
  state.pc = new RTCPeerConnection({ iceServers: state.iceServers });
  state.pc.addTransceiver("video", { direction: "recvonly" });
  state.channel = state.pc.createDataChannel("control", { ordered: true });
  state.channel.onopen = () => {
    state.retryAttempts = 0;
    setConnection("Connected — awaiting host consent");
  };
  state.channel.onclose = () => {
    state.controlEnabled = false;
    elements.control.textContent = "Control disabled by host";
  };
  state.channel.onmessage = (event) => {
    try {
      const message = JSON.parse(event.data);
      if (message.type === "control_status") {
        state.controlEnabled = message.enabled === true;
        if (!state.controlEnabled) {
          state.pressedKeys.clear();
          state.pressedButtons.clear();
        }
        elements.control.textContent = state.controlEnabled
          ? "Host enabled control"
          : "Control disabled by host";
        setConnection(state.controlEnabled ? "Connected — control enabled" : "Connected — view only");
      }
    } catch {
      showError("Received an invalid control status from the host.");
    }
  };
  state.pc.ontrack = (event) => {
    elements.video.srcObject = event.streams[0];
    elements.placeholder.hidden = true;
    setConnection("Streaming");
  };
  state.pc.onconnectionstatechange = () => {
    if (state.pc && ["failed", "closed", "disconnected"].includes(state.pc.connectionState)) {
      setConnection(`WebRTC ${state.pc.connectionState}`);
    }
    if (state.pc && state.pc.connectionState === "failed" && state.socket) {
      state.socket.close();
    }
  };
  state.pc.onicecandidate = (event) => {
    if (
      !event.candidate || !state.hostId ||
      !state.socket || state.socket.readyState !== WebSocket.OPEN
    ) return;
    const candidate = event.candidate.toJSON();
    sendSignal({
      type: "ice-candidate",
      receiver: state.hostId,
      payload: {
        candidate: candidate.candidate,
        sdpMid: candidate.sdpMid,
        sdpMLineIndex: candidate.sdpMLineIndex,
      },
    });
  };
  const offer = await state.pc.createOffer();
  await state.pc.setLocalDescription(offer);
  sendSignal({
    type: "offer",
    receiver: hostId,
    payload: { sdp: state.pc.localDescription.sdp },
  });
  setConnection("Connecting to host");
}

async function handleSignal(message) {
  if (message.type === "error") throw new Error(message.message || "Signaling server rejected the request.");
  if (message.type === "joined") {
    if (message.role !== "viewer") throw new Error("This token is not authorized as a viewer.");
    showError("");
    state.selfId = message.peer_id;
    state.iceServers = Array.isArray(message.ice_servers) ? message.ice_servers : [];
    const host = message.peers.find((peer) => peer.role === "host");
    if (host) await createOffer(host.peer_id);
    else setConnection("Waiting for host");
  } else if (message.type === "peer_joined" && message.role === "host") {
    await createOffer(message.peer_id);
  } else if (message.type === "peer_left" && message.role === "host") {
    stopPeer();
    setConnection("Host disconnected");
  } else if (message.type === "answer" && state.pc) {
    if (message.sender !== state.hostId || message.receiver !== state.selfId) {
      throw new Error("Received an answer from an unexpected peer.");
    }
    await state.pc.setRemoteDescription(message.payload);
    setConnection("Connected — view only");
  } else if (message.type === "ice-candidate" && state.pc) {
    if (message.sender !== state.hostId) throw new Error("Received ICE from an unexpected peer.");
    const data = message.payload;
    if (!data.candidate) {
      await state.pc.addIceCandidate(null);
    } else {
      await state.pc.addIceCandidate({
        candidate: data.candidate,
        sdpMid: data.sdpMid,
        sdpMLineIndex: data.sdpMLineIndex,
      });
    }
  }
}

function openSignalingSocket() {
  const scheme = location.protocol === "https:" ? "wss:" : "ws:";
  const socket = new WebSocket(`${scheme}//${location.host}/ws`);
  state.socket = socket;
  setConnection("Connecting to signaling server");
  socket.onopen = () => socket.send(JSON.stringify({
    type: "join",
    token: elements.token.value.trim(),
  }));
  socket.onmessage = async (event) => {
    try {
      await handleSignal(JSON.parse(event.data));
    } catch (error) {
      showError(error instanceof Error ? error.message : "Connection failed.");
      disconnect();
    }
  };
  socket.onerror = () => showError("Unable to connect to the signaling server.");
  socket.onclose = () => {
    if (state.socket !== socket) return;
    state.socket = null;
    stopPeer();
    if (state.userDisconnected) return;
    const delay = Math.min(1000 * (2 ** state.retryAttempts), 30_000);
    state.retryAttempts += 1;
    setConnection(`Disconnected — retrying in ${Math.ceil(delay / 1000)}s`);
    state.retryTimer = setTimeout(() => {
      state.retryTimer = null;
      if (!state.userDisconnected) openSignalingSocket();
    }, delay);
  };
}

function connect() {
  if (!elements.token.value.trim()) {
    showError("Paste a viewer token before connecting.");
    return;
  }
  showError("");
  state.userDisconnected = false;
  state.retryAttempts = 0;
  elements.connect.disabled = true;
  elements.disconnect.disabled = false;
  elements.token.disabled = true;
  openSignalingSocket();
}

function pointerCoordinates(event) {
  const bounds = elements.video.getBoundingClientRect();
  const videoWidth = elements.video.videoWidth;
  const videoHeight = elements.video.videoHeight;
  if (!bounds.width || !bounds.height || !videoWidth || !videoHeight) return null;
  const scale = Math.min(bounds.width / videoWidth, bounds.height / videoHeight);
  const contentWidth = videoWidth * scale;
  const contentHeight = videoHeight * scale;
  const left = bounds.left + (bounds.width - contentWidth) / 2;
  const top = bounds.top + (bounds.height - contentHeight) / 2;
  if (
    event.clientX < left || event.clientX > left + contentWidth ||
    event.clientY < top || event.clientY > top + contentHeight
  ) return null;
  return {
    x: (event.clientX - left) / contentWidth,
    y: (event.clientY - top) / contentHeight,
  };
}

function mouseButton(button) {
  return ({ 0: "left", 1: "middle", 2: "right" })[button] || null;
}

elements.video.addEventListener("pointermove", (event) => {
  const point = pointerCoordinates(event);
  if (point) sendControl("mouse_move", point);
});
elements.video.addEventListener("pointerdown", (event) => {
  const button = mouseButton(event.button);
  const point = pointerCoordinates(event);
  if (!button || !point) return;
  event.preventDefault();
  elements.video.setPointerCapture(event.pointerId);
  sendControl("mouse_move", point);
  sendControl("mouse_down", { button });
  state.pressedButtons.add(button);
});
elements.video.addEventListener("pointerup", (event) => {
  const button = mouseButton(event.button);
  if (button && state.pressedButtons.has(button)) {
    sendControl("mouse_up", { button });
    state.pressedButtons.delete(button);
  }
});
elements.video.addEventListener("contextmenu", (event) => event.preventDefault());
elements.video.addEventListener("wheel", (event) => {
  event.preventDefault();
  const scale = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 1 : 0.1;
  sendControl("mouse_scroll", {
    deltaX: Math.max(-1000, Math.min(1000, Math.round(-event.deltaX * scale))),
    deltaY: Math.max(-1000, Math.min(1000, Math.round(-event.deltaY * scale))),
  });
}, { passive: false });
window.addEventListener("keydown", (event) => {
  if (!state.controlEnabled || event.repeat) return;
  event.preventDefault();
  sendControl("key_down", { key: event.key });
  state.pressedKeys.add(event.key);
});
window.addEventListener("keyup", (event) => {
  if (!state.controlEnabled) return;
  event.preventDefault();
  sendControl("key_up", { key: event.key });
  state.pressedKeys.delete(event.key);
});
window.addEventListener("blur", () => {
  for (const key of state.pressedKeys) sendControl("key_up", { key });
  for (const button of state.pressedButtons) sendControl("mouse_up", { button });
  state.pressedKeys.clear();
  state.pressedButtons.clear();
});

elements.connect.addEventListener("click", connect);
elements.disconnect.addEventListener("click", disconnect);
elements.video.addEventListener("loadeddata", () => { state.frames = 0; });
if ("requestVideoFrameCallback" in HTMLVideoElement.prototype) {
  let lastSample = performance.now();
  const countFrame = () => {
    state.frames += 1;
    const now = performance.now();
    if (now - lastSample >= 1000) {
      elements.fps.textContent = `${Math.round(state.frames * 1000 / (now - lastSample))} FPS`;
      state.frames = 0;
      lastSample = now;
    }
    elements.video.requestVideoFrameCallback(countFrame);
  };
  elements.video.requestVideoFrameCallback(countFrame);
}

