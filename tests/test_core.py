"""Unit tests for WayVR Translator (intended to run inside Flatpak runtime)."""

from __future__ import annotations

import json
import os
import socket
import struct
import sys
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

# Ensure package is importable whether run from /app/share/wayvr-translator or repo root
for candidate in ("/app/share/wayvr-translator", str(Path(__file__).resolve().parents[1] / "src")):
    if os.path.isdir(candidate) and candidate not in sys.path:
        sys.path.insert(0, candidate)

from wayvr_translator.config import AppConfig, load_config, save_config
from wayvr_translator.translator import (
    TranslationError,
    build_chat_payload,
    prepare_image_bytes,
    translate_image,
)
from wayvr_translator.wayvr_ipc import (
    CONNECTION_MAGIC,
    PROTOCOL_VERSION,
    WayVRIPCClient,
    WayVRIPCError,
    encode_packet,
    read_packet,
)
from wayvr_translator.wayvr_panel import get_bundled_panel_xml


class TestRuntimeDependencies(unittest.TestCase):
    def test_gtk4_adw_gst_pipewire_available(self) -> None:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        gi.require_version("Gst", "1.0")
        gi.require_version("GdkPixbuf", "2.0")
        gi.require_version("Soup", "3.0")
        from gi.repository import Adw, GdkPixbuf, Gst, Gtk, Soup

        self.assertIsNotNone(Gtk)
        self.assertIsNotNone(Adw)
        self.assertIsNotNone(GdkPixbuf)
        self.assertIsNotNone(Soup)
        Gst.init(None)
        self.assertIsNotNone(
            Gst.ElementFactory.find("pipewiresrc"),
            "pipewiresrc GStreamer plugin must be available in Flatpak runtime",
        )
        self.assertIsNotNone(Gst.ElementFactory.find("videoconvert"))
        self.assertIsNotNone(Gst.ElementFactory.find("appsink"))

    def test_panel_xml_is_valid(self) -> None:
        xml_path = get_bundled_panel_xml()
        self.assertTrue(xml_path.is_file(), f"Missing panel.xml at {xml_path}")
        tree = ET.parse(xml_path)
        root = tree.getroot()
        self.assertEqual(root.tag, "layout")
        self.assertEqual(root.attrib.get("version"), "2")


class TestConfig(unittest.TestCase):
    def test_save_and_load_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig(
                api_key="test-key-123",
                model="gemini-3.5-flash-lite",
                font_size=26,
                restore_token="tok-abc",
            )
            save_config(cfg, cfg_path)
            mode = os.stat(cfg_path).st_mode & 0o777
            self.assertEqual(mode, 0o600)

            loaded = load_config(cfg_path)
            self.assertEqual(loaded.api_key, "test-key-123")
            self.assertEqual(loaded.font_size, 26)
            self.assertEqual(loaded.restore_token, "tok-abc")

    def test_env_api_key_fallback(self) -> None:
        cfg = AppConfig(api_key="")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "env-gemini-key"}, clear=False):
            self.assertEqual(cfg.effective_api_key(), "env-gemini-key")


class TestTranslator(unittest.TestCase):
    def test_jpeg_compression_and_translate_mock(self) -> None:
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "sample.png"
            pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 2000, 1000)
            pixbuf.fill(0x223344FF)
            pixbuf.savev(str(img_path), "png", [], [])

            data, mime = prepare_image_bytes(
                img_path, compress=True, max_dim=1600, jpeg_quality=85
            )
            self.assertEqual(mime, "image/jpeg")
            self.assertTrue(data.startswith(b"\xff\xd8"))

            cfg = AppConfig(api_key="sk-test", model="gemini-3.5-flash-lite")
            payload = build_chat_payload(data, mime, cfg)
            self.assertEqual(payload["model"], "gemini-3.5-flash-lite")
            self.assertTrue(
                payload["messages"][1]["content"][1]["image_url"]["url"].startswith(
                    "data:image/jpeg;base64,"
                )
            )

            fake_resp_body = json.dumps(
                {"choices": [{"message": {"content": "START HERE → 从这里开始"}}]}
            ).encode("utf-8")

            with mock.patch(
                "wayvr_translator.translator._http_post_json",
                return_value=(200, fake_resp_body),
            ) as m:
                out = translate_image(img_path, cfg)
                self.assertEqual(out, "START HERE → 从这里开始")
                self.assertEqual(m.call_count, 1)

    def test_missing_api_key_raises(self) -> None:
        cfg = AppConfig(api_key="")
        with mock.patch.dict(
            os.environ,
            {"WAYVR_TRANSLATOR_API_KEY": "", "GEMINI_API_KEY": "", "OPENAI_API_KEY": ""},
            clear=False,
        ):
            with self.assertRaises(TranslationError):
                translate_image("/nonexistent.png", cfg)


class TestWayVRIPC(unittest.TestCase):
    def test_ipc_framing_and_mock_server(self) -> None:
        raw = encode_packet({"Ping": 1})
        (length,) = struct.unpack(">I", raw[:4])
        self.assertEqual(length, len(raw) - 4)
        self.assertEqual(json.loads(raw[4:].decode("utf-8")), {"Ping": 1})

        received: list[dict] = []
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = os.path.join(tmp, "mock_wayvr.sock")
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(sock_path)
            srv.listen(1)

            def serve() -> None:
                conn, _ = srv.accept()
                try:
                    hs = read_packet(conn)
                    received.append(hs)
                    conn.sendall(encode_packet({"HandshakeSuccess": {"runtime": "mock"}}))
                    for _ in range(2):
                        received.append(read_packet(conn))
                finally:
                    conn.close()
                    srv.close()

            t = threading.Thread(target=serve, daemon=True)
            t.start()

            with WayVRIPCClient(socket_name=sock_path, timeout=2.0) as client:
                client.panel_set_text("wayvr-translator", "label_translation", "你好")
                client.send_haptics(0, 0.25, 0.05, 100.0)

            t.join(timeout=2.0)
            self.assertEqual(len(received), 3)
            self.assertEqual(received[0]["Handshake"]["protocol_version"], PROTOCOL_VERSION)
            self.assertEqual(received[0]["Handshake"]["magic"], CONNECTION_MAGIC)
            self.assertEqual(
                received[1]["WlxPanelModify"]["command"], {"SetText": "你好"}
            )
            self.assertIn("WlxDeviceHaptics", received[2])

    def test_ipc_timeout_raises_wayvr_ipc_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = os.path.join(tmp, "silent_wayvr.sock")
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(sock_path)
            srv.listen(1)
            try:
                with self.assertRaises(WayVRIPCError):
                    WayVRIPCClient(socket_name=sock_path, timeout=0.1).connect()
            finally:
                srv.close()


class TestPortalCrop(unittest.TestCase):
    def test_grab_to_png_crops_top_titlebar(self) -> None:
        from wayvr_translator.portal import PortalPipeWireCapturer, _FrameData

        cap = PortalPipeWireCapturer()
        cap._pipeline = object()  # type: ignore[assignment]
        cap._node_id = 1
        w, h = 100, 80
        cap._latest_frame = _FrameData(
            rgb_bytes=bytes(w * h * 3),
            width=w,
            height=h,
            rowstride=w * 3,
            timestamp=0.0,
        )
        cap._frame_event.set()

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cropped.png"
            out_w, out_h = cap.grab_to_png(out, crop_top_px=36)
            self.assertEqual((out_w, out_h), (100, 44))
            self.assertTrue(out.is_file())


class TestI18n(unittest.TestCase):
    def test_zh_en_key_parity_and_localized_panel(self) -> None:
        from wayvr_translator.i18n import (
            STRINGS,
            default_system_prompt,
            is_default_prompt,
            resolve_language,
            tr,
        )
        from wayvr_translator.wayvr_panel import render_panel_xml

        self.assertEqual(set(STRINGS["zh"].keys()), set(STRINGS["en"].keys()))
        self.assertEqual(resolve_language("zh"), "zh")
        self.assertEqual(resolve_language("en"), "en")
        self.assertEqual(tr("btn_settings", "en"), "⚙ Settings")
        self.assertEqual(tr("btn_settings", "zh"), "⚙ 设置")
        self.assertTrue(is_default_prompt(default_system_prompt("zh")))
        self.assertTrue(is_default_prompt(default_system_prompt("en")))
        self.assertFalse(is_default_prompt("My custom prompt"))

        en_xml = render_panel_xml("en")
        zh_xml = render_panel_xml("zh")
        self.assertIn('text="Translate"', en_xml)
        self.assertIn('text="截屏翻译"', zh_xml)
        ET.fromstring(en_xml)
        ET.fromstring(zh_xml)


if __name__ == "__main__":
    unittest.main()
