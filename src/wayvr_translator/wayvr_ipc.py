"""WayVR IPC client (protocol v6, big-endian u32 length + UTF-8 JSON)."""

from __future__ import annotations

import json
import socket
import struct
from pathlib import Path

PROTOCOL_VERSION = 6
CONNECTION_MAGIC = "wayvr_ipc"
DEFAULT_SOCKET_NAME = "/tmp/wayvr_ipc.sock"


class WayVRIPCError(RuntimeError):
    """Raised when communicating with the WayVR IPC server fails."""


def encode_packet(obj: dict) -> bytes:
    payload = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return struct.pack(">I", len(payload)) + payload


def read_packet(sock: socket.socket, max_size: int = 128 * 1024) -> dict:
    header = _recv_exact(sock, 4)
    (size,) = struct.unpack(">I", header)
    if size > max_size:
        raise WayVRIPCError(f"IPC 响应包过大 ({size} bytes)")
    payload = _recv_exact(sock, size)
    try:
        return json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WayVRIPCError(f"解析 WayVR IPC 响应失败: {exc}") from exc


def _recv_exact(sock: socket.socket, count: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < count:
        try:
            chunk = sock.recv(count - len(chunks))
        except OSError as exc:
            raise WayVRIPCError(f"读取 WayVR IPC 响应超时或失败: {exc}") from exc
        if not chunk:
            raise WayVRIPCError("WayVR IPC 连接已断开")
        chunks.extend(chunk)
    return bytes(chunks)


class WayVRIPCClient:
    """Short-lived or reusable client for WayVR's Unix domain IPC socket."""

    def __init__(
        self,
        client_name: str = "wayvr-translator",
        socket_name: str = DEFAULT_SOCKET_NAME,
        timeout: float = 2.0,
    ) -> None:
        self.client_name = client_name
        self.socket_name = socket_name
        self.timeout = timeout
        self._sock: socket.socket | None = None

    def connect(self) -> None:
        if self._sock is not None:
            return

        # WayVR uses interprocess::local_socket::GenericNamespaced on Linux,
        # which maps "/tmp/wayvr_ipc.sock" to the abstract socket "\0/tmp/wayvr_ipc.sock".
        candidates = [f"\x00{self.socket_name}", self.socket_name]
        last_err: OSError | None = None
        sock: socket.socket | None = None

        for addr in candidates:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(self.timeout)
            try:
                s.connect(addr)
                sock = s
                break
            except OSError as exc:
                s.close()
                last_err = exc

        if sock is None:
            raise WayVRIPCError(f"无法连接 WayVR IPC ({self.socket_name}): {last_err}")

        try:
            handshake = {
                "Handshake": {
                    "protocol_version": PROTOCOL_VERSION,
                    "magic": CONNECTION_MAGIC,
                    "client_name": self.client_name,
                }
            }
            sock.sendall(encode_packet(handshake))
            resp = read_packet(sock)
            if "HandshakeSuccess" not in resp:
                raise WayVRIPCError(f"WayVR IPC 握手失败: {resp}")
            self._sock = sock
        except WayVRIPCError:
            sock.close()
            raise
        except OSError as exc:
            sock.close()
            raise WayVRIPCError(f"WayVR IPC 握手通信失败: {exc}") from exc

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def __enter__(self) -> "WayVRIPCClient":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _send(self, packet: dict) -> None:
        if self._sock is None:
            self.connect()
        assert self._sock is not None
        try:
            self._sock.sendall(encode_packet(packet))
        except OSError as exc:
            self.close()
            raise WayVRIPCError(f"发送 WayVR IPC 消息失败: {exc}") from exc

    def panel_modify(self, overlay: str, element: str, command: dict) -> None:
        self._send(
            {
                "WlxPanelModify": {
                    "overlay": overlay,
                    "element": element,
                    "command": command,
                }
            }
        )

    def panel_set_text(self, overlay: str, element: str, text: str) -> None:
        self.panel_modify(overlay, element, {"SetText": text})

    def panel_set_image(self, overlay: str, element: str, image_path: str | Path) -> None:
        self.panel_modify(overlay, element, {"SetImage": str(image_path)})

    def panel_set_visible(self, overlay: str, element: str, visible: bool) -> None:
        self.panel_modify(overlay, element, {"SetVisible": bool(visible)})

    def panel_set_color(self, overlay: str, element: str, color: str) -> None:
        self.panel_modify(overlay, element, {"SetColor": color})

    def panel_reload(self, overlay: str) -> None:
        self._send({"WlxPanelReload": {"overlay": overlay}})

    def send_haptics(
        self,
        device_idx: int = 0,
        intensity: float = 0.25,
        duration: float = 0.05,
        frequency: float = 100.0,
    ) -> None:
        self._send(
            {
                "WlxDeviceHaptics": [
                    int(device_idx),
                    {
                        "intensity": float(intensity),
                        "duration": float(duration),
                        "frequency": float(frequency),
                    },
                ]
            }
        )


def push_panel_update(
    overlay: str,
    *,
    text: str | None = None,
    status: str | None = None,
    image_path: str | Path | None = None,
    show_image: bool | None = None,
    haptics: bool = False,
    haptics_intensity: float = 0.85,
    haptics_duration: float = 0.25,
) -> bool:
    """Best-effort update to the WayVR custom panel; returns False if WayVR is not running."""
    try:
        with WayVRIPCClient() as client:
            if status is not None:
                client.panel_set_text(overlay, "label_status", status)
            if text is not None:
                client.panel_set_text(overlay, "label_translation", text)
            if image_path is not None:
                client.panel_set_image(overlay, "sprite_preview", image_path)
            if show_image is not None:
                client.panel_set_visible(overlay, "box_preview", show_image)
            if haptics and haptics_intensity > 0 and haptics_duration > 0:
                for dev_idx in (0, 1):
                    client.send_haptics(
                        device_idx=dev_idx,
                        intensity=haptics_intensity,
                        duration=haptics_duration,
                        frequency=160.0,
                    )
        return True
    except WayVRIPCError:
        return False
