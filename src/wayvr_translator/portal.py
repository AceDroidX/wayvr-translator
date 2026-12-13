"""XDG Desktop Portal ScreenCast + GStreamer PipeWire frame capturer."""

from __future__ import annotations

import os
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
gi.require_version("Gst", "1.0")
from gi.repository import GdkPixbuf, Gio, GLib, Gst

PORTAL_BUS_NAME = "org.freedesktop.portal.Desktop"
PORTAL_OBJ_PATH = "/org/freedesktop/portal/desktop"
SCREENCAST_IFACE = "org.freedesktop.portal.ScreenCast"
REQUEST_IFACE = "org.freedesktop.portal.Request"
SESSION_IFACE = "org.freedesktop.portal.Session"


class CaptureError(RuntimeError):
    """Raised when ScreenCast portal negotiation or frame capture fails."""


@dataclass
class _FrameData:
    rgb_bytes: bytes
    width: int
    height: int
    rowstride: int
    timestamp: float


class PortalPipeWireCapturer:
    """Maintains a persistent ScreenCast Portal + GStreamer pipewiresrc session."""

    def __init__(self) -> None:
        Gst.init(None)
        self._lock = threading.Lock()
        self._frame_event = threading.Event()
        self._latest_frame: _FrameData | None = None
        self._bus: Gio.DBusConnection | None = None
        self._session_path: str | None = None
        self._pw_fd: int | None = None
        self._node_id: int | None = None
        self._pipeline: Gst.Pipeline | None = None
        self._pipeline_error: str | None = None

    @property
    def is_connected(self) -> bool:
        return self._pipeline is not None and self._node_id is not None

    def _get_bus(self) -> Gio.DBusConnection:
        if self._bus is None:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        return self._bus

    def _sender_token(self) -> str:
        unique = self._get_bus().get_unique_name()
        return unique.lstrip(":").replace(".", "_")

    def _portal_request(
        self,
        method: str,
        build_args: Callable[[str], GLib.Variant],
        timeout_sec: float = 120.0,
    ) -> dict:
        bus = self._get_bus()
        handle_token = f"wayvr_translator_{uuid.uuid4().hex[:12]}"
        expected_path = (
            f"/org/freedesktop/portal/desktop/request/"
            f"{self._sender_token()}/{handle_token}"
        )

        done = threading.Event()
        result_box: dict = {}

        def on_response(
            _conn,
            _sender,
            _obj_path,
            _iface,
            _signal,
            params,
        ) -> None:
            response_code, results = params.unpack()
            result_box["code"] = response_code
            result_box["results"] = results
            done.set()

        sub_id = bus.signal_subscribe(
            PORTAL_BUS_NAME,
            REQUEST_IFACE,
            "Response",
            expected_path,
            None,
            Gio.DBusSignalFlags.NONE,
            on_response,
        )

        try:
            call_res = bus.call_sync(
                PORTAL_BUS_NAME,
                PORTAL_OBJ_PATH,
                SCREENCAST_IFACE,
                method,
                build_args(handle_token),
                GLib.VariantType("(o)"),
                Gio.DBusCallFlags.NONE,
                -1,
                None,
            )
            actual_path = call_res.unpack()[0]
            if actual_path != expected_path:
                bus.signal_unsubscribe(sub_id)
                sub_id = bus.signal_subscribe(
                    PORTAL_BUS_NAME,
                    REQUEST_IFACE,
                    "Response",
                    actual_path,
                    None,
                    Gio.DBusSignalFlags.NONE,
                    on_response,
                )

            # Pump default main context while waiting if called from a worker thread
            # or wait directly when the GTK main loop is already pumping.
            if not done.wait(timeout=timeout_sec):
                raise CaptureError(f"等待系统窗口选择超时 ({method})")
        finally:
            bus.signal_unsubscribe(sub_id)

        code = result_box.get("code", 2)
        if code == 1:
            raise CaptureError("已取消窗口选择。")
        if code != 0:
            raise CaptureError(f"系统 ScreenCast Portal 返回错误码：{code} ({method})")
        return result_box.get("results", {})

    def connect(
        self,
        restore_token: str = "",
        parent_window: str = "",
    ) -> str:
        """Start ScreenCast session and return the (possibly updated) restore_token."""
        self.close()

        if Gst.ElementFactory.find("pipewiresrc") is None:
            raise CaptureError("当前环境缺少 GStreamer pipewiresrc 插件。")

        session_token = f"wayvr_sess_{uuid.uuid4().hex[:12]}"

        # 1. CreateSession
        create_res = self._portal_request(
            "CreateSession",
            lambda handle_token: GLib.Variant(
                "(a{sv})",
                (
                    {
                        "handle_token": GLib.Variant("s", handle_token),
                        "session_handle_token": GLib.Variant("s", session_token),
                    },
                ),
            ),
        )
        session_path = create_res.get("session_handle")
        if not session_path:
            raise CaptureError("Portal 未返回有效 session_handle。")
        self._session_path = session_path

        # 2. SelectSources (types=2 -> Window, persist_mode=2 -> persistent token)
        select_opts: dict[str, GLib.Variant] = {
            "types": GLib.Variant("u", 2),
            "multiple": GLib.Variant("b", False),
            "cursor_mode": GLib.Variant("u", 1),  # Hidden cursor
            "persist_mode": GLib.Variant("u", 2),
        }
        if restore_token:
            select_opts["restore_token"] = GLib.Variant("s", restore_token)

        self._portal_request(
            "SelectSources",
            lambda handle_token: GLib.Variant(
                "(oa{sv})",
                (
                    session_path,
                    {
                        "handle_token": GLib.Variant("s", handle_token),
                        **select_opts,
                    },
                ),
            ),
        )

        # 3. Start
        start_res = self._portal_request(
            "Start",
            lambda handle_token: GLib.Variant(
                "(osa{sv})",
                (
                    session_path,
                    parent_window,
                    {"handle_token": GLib.Variant("s", handle_token)},
                ),
            ),
        )

        streams = start_res.get("streams") or []
        if not streams:
            raise CaptureError("未获取到任何窗口视频流。")

        node_id = int(streams[0][0])
        new_token = str(start_res.get("restore_token") or restore_token or "")

        # 4. OpenPipeWireRemote -> Unix FD
        bus = self._get_bus()
        reply, fd_list = bus.call_with_unix_fd_list_sync(
            PORTAL_BUS_NAME,
            PORTAL_OBJ_PATH,
            SCREENCAST_IFACE,
            "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (session_path, {})),
            GLib.VariantType("(h)"),
            Gio.DBusCallFlags.NONE,
            -1,
            None,
            None,
        )
        fd_idx = reply.unpack()[0]
        if fd_list is None:
            raise CaptureError("Portal 未返回 PipeWire FD。")
        pw_fd = fd_list.get(fd_idx)

        self._node_id = node_id
        self._pw_fd = pw_fd
        self._start_pipeline(pw_fd, node_id)
        return new_token

    def _start_pipeline(self, pw_fd: int, node_id: int) -> None:
        desc = (
            f"pipewiresrc fd={pw_fd} path={node_id} keepalive-time=1000 "
            "do-timestamp=true ! "
            "videoconvert ! video/x-raw,format=RGB ! "
            "appsink name=sink emit-signals=true max-buffers=1 drop=true sync=false"
        )
        pipeline = Gst.parse_launch(desc)
        sink = pipeline.get_by_name("sink")
        if sink is None:
            raise CaptureError("初始化 GStreamer appsink 失败。")

        sink.connect("new-sample", self._on_new_sample)
        bus = pipeline.get_bus()
        if bus is not None:
            bus.add_signal_watch()
            bus.connect("message::error", self._on_gst_error)
            bus.connect("message::eos", self._on_gst_eos)

        self._pipeline_error = None
        ret = pipeline.set_state(Gst.State.PLAYING)
        if ret == Gst.StateChangeReturn.FAILURE:
            pipeline.set_state(Gst.State.NULL)
            raise CaptureError("启动 PipeWire 视频流失败。")

        self._pipeline = pipeline

    def _on_gst_error(self, _bus, msg) -> None:
        err, _dbg = msg.parse_error()
        self._pipeline_error = f"PipeWire 视频流异常：{err.message}"
        self._frame_event.set()

    def _on_gst_eos(self, _bus, _msg) -> None:
        self._pipeline_error = "目标窗口视频流已结束，请重新选择窗口。"
        self._frame_event.set()

    def _on_new_sample(self, sink) -> Gst.FlowReturn:
        sample = sink.emit("pull-sample")
        if sample is None:
            return Gst.FlowReturn.OK

        caps = sample.get_caps()
        buf = sample.get_buffer()
        if caps is None or buf is None:
            return Gst.FlowReturn.OK

        struct = caps.get_structure(0)
        ok_w, width = struct.get_int("width")
        ok_h, height = struct.get_int("height")
        if not (ok_w and ok_h) or width <= 0 or height <= 0:
            return Gst.FlowReturn.OK

        ok_map, map_info = buf.map(Gst.MapFlags.READ)
        if not ok_map:
            return Gst.FlowReturn.OK

        try:
            raw = bytes(map_info.data)
            rowstride = len(raw) // height
            frame = _FrameData(
                rgb_bytes=raw,
                width=width,
                height=height,
                rowstride=rowstride,
                timestamp=time.monotonic(),
            )
            with self._lock:
                self._latest_frame = frame
            self._frame_event.set()
        finally:
            buf.unmap(map_info)

        return Gst.FlowReturn.OK

    def grab_to_png(
        self,
        output_path: str | Path,
        wait_timeout: float = 4.0,
        crop_top_px: int = 0,
    ) -> tuple[int, int]:
        if not self.is_connected:
            raise CaptureError("尚未绑定目标窗口，请先点击「🪟 选择窗口」。")

        if not self._frame_event.wait(timeout=wait_timeout):
            raise CaptureError(
                "尚未收到目标窗口画面（窗口可能已最小化或暂停渲染，请确保窗口未最小化）。"
            )

        if self._pipeline_error:
            err = self._pipeline_error
            self.close()
            raise CaptureError(err)

        with self._lock:
            frame = self._latest_frame

        if frame is None:
            raise CaptureError("未获取到有效画面帧。")

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        gbytes = GLib.Bytes.new(frame.rgb_bytes)
        pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(
            gbytes,
            GdkPixbuf.Colorspace.RGB,
            False,
            8,
            frame.width,
            frame.height,
            frame.rowstride,
        )

        crop_y = max(0, int(crop_top_px))
        if 0 < crop_y < frame.height:
            pixbuf = pixbuf.new_subpixbuf(0, crop_y, frame.width, frame.height - crop_y)

        pixbuf.savev(str(out), "png", [], [])
        return pixbuf.get_width(), pixbuf.get_height()

    def close(self) -> None:
        if self._pipeline is not None:
            try:
                self._pipeline.set_state(Gst.State.NULL)
            except Exception:
                pass
            self._pipeline = None

        if self._pw_fd is not None:
            try:
                os.close(self._pw_fd)
            except OSError:
                pass
            self._pw_fd = None

        if self._session_path is not None and self._bus is not None:
            try:
                self._bus.call_sync(
                    PORTAL_BUS_NAME,
                    self._session_path,
                    SESSION_IFACE,
                    "Close",
                    None,
                    None,
                    Gio.DBusCallFlags.NONE,
                    1000,
                    None,
                )
            except Exception:
                pass
            self._session_path = None

        self._node_id = None
        with self._lock:
            self._latest_frame = None
        self._frame_event.clear()
