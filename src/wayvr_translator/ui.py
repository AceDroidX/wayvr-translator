"""GTK4 + Libadwaita VR-friendly standalone panel for WayVR Translator."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from . import APP_ID, APP_NAME
from .config import AppConfig, get_cache_dir, load_config, save_config
from .i18n import LANG_OPTIONS, default_system_prompt, is_default_prompt, tr
from .portal import CaptureError, PortalPipeWireCapturer
from .translator import TranslationError, translate_image
from .wayvr_ipc import push_panel_update
from .wayvr_panel import install_wayvr_panel


@dataclass
class HistoryEntry:
    timestamp: str
    image_path: Path
    translation: str
    elapsed_sec: float


def _make_wayvr_preview(
    image_path: Path,
    box_w: int = 640,
    box_h: int = 360,
) -> Path:
    """Create a 1:1 letterboxed preview PNG for WayVR wgui (which does not scale bitmaps)."""
    preview_path = image_path.with_name(f"{image_path.stem}_wayvr.png")
    if preview_path.is_file():
        return preview_path

    src = GdkPixbuf.Pixbuf.new_from_file(str(image_path))
    sw, sh = src.get_width(), src.get_height()
    if sw <= 0 or sh <= 0:
        return image_path

    scale = min(box_w / float(sw), box_h / float(sh))
    tw = max(1, int(round(sw * scale)))
    th = max(1, int(round(sh * scale)))
    scaled = src.scale_simple(tw, th, GdkPixbuf.InterpType.BILINEAR)

    canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, box_w, box_h)
    canvas.fill(0x171B22FF)
    ox = (box_w - tw) // 2
    oy = (box_h - th) // 2
    scaled.copy_area(0, 0, tw, th, canvas, ox, oy)
    canvas.savev(str(preview_path), "png", [], [])
    return preview_path


def _build_css(font_size: int) -> bytes:
    return f"""
    window, .background {{
        background-color: #101318;
        color: #f3f6fb;
    }}
    .vr-toolbar button {{
        min-height: 52px;
        min-width: 56px;
        padding: 8px 14px;
        font-size: 16px;
        font-weight: 700;
        border-radius: 12px;
    }}
    .vr-primary-btn {{
        background-color: #2d7ff9;
        color: #ffffff;
    }}
    .vr-primary-btn:hover {{
        background-color: #4690ff;
    }}
    .vr-translation-view, .vr-translation-view text {{
        background-color: #171b22;
        color: #f5f7fa;
        font-size: {font_size}px;
        line-height: 1.45;
    }}
    .vr-card {{
        background-color: #171b22;
        border: 1px solid #2b3240;
        border-radius: 12px;
    }}
    .vr-status {{
        color: #a6b2c6;
        font-size: 15px;
    }}
    """.encode("utf-8")


class SettingsDialog(Adw.Window):
    """Settings dialog for Language, API, image compression, prompt, and WayVR panel."""

    def __init__(self, parent: "MainWindow", config: AppConfig, on_saved) -> None:
        lang = config.language
        super().__init__(
            transient_for=parent,
            modal=True,
            title=tr("settings_title", lang),
        )
        self.set_default_size(640, 680)
        self._config = config
        self._on_saved = on_saved
        self._lang = lang

        toolbar_view = Adw.ToolbarView()
        header = Adw.HeaderBar()

        btn_save = Gtk.Button(label=tr("settings_save", lang))
        btn_save.add_css_class("suggested-action")
        btn_save.connect("clicked", self._handle_save)
        header.pack_end(btn_save)
        toolbar_view.add_top_bar(header)

        scroll = Gtk.ScrolledWindow(vexpand=True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        content.set_margin_top(16)
        content.set_margin_bottom(20)
        content.set_margin_start(18)
        content.set_margin_end(18)

        # General / Language group
        general_group = Adw.PreferencesGroup(title=tr("group_general", lang))
        lang_model = Gtk.StringList.new([label for _code, label in LANG_OPTIONS])
        self._combo_lang = Adw.ComboRow(
            title=tr("row_language", lang),
            subtitle=tr("row_language_sub", lang),
            model=lang_model,
        )
        lang_codes = [code for code, _label in LANG_OPTIONS]
        selected_idx = lang_codes.index(config.language) if config.language in lang_codes else 0
        self._combo_lang.set_selected(selected_idx)
        self._combo_lang.connect("notify::selected", self._on_language_changed)
        general_group.add(self._combo_lang)
        content.append(general_group)

        # API group
        api_group = Adw.PreferencesGroup(title=tr("group_api", lang))
        self._entry_base_url = Adw.EntryRow(title=tr("row_base_url", lang))
        self._entry_base_url.set_text(config.base_url)
        api_group.add(self._entry_base_url)

        self._entry_api_key = Adw.PasswordEntryRow(title=tr("row_api_key", lang))
        self._entry_api_key.set_text(config.api_key)
        api_group.add(self._entry_api_key)

        self._entry_model = Adw.EntryRow(title=tr("row_model", lang))
        self._entry_model.set_text(config.model)
        api_group.add(self._entry_model)

        self._entry_proxy = Adw.EntryRow(title=tr("row_proxy", lang))
        self._entry_proxy.set_text(config.proxy_url)
        api_group.add(self._entry_proxy)
        content.append(api_group)

        # Compression & Crop group
        img_group = Adw.PreferencesGroup(title=tr("group_image", lang))
        self._switch_compress = Adw.SwitchRow(
            title=tr("row_compress", lang),
            subtitle=tr("row_compress_sub", lang),
        )
        self._switch_compress.set_active(config.compress_image)
        img_group.add(self._switch_compress)

        self._spin_dim = Adw.SpinRow.new_with_range(640, 3840, 160)
        self._spin_dim.set_title(tr("row_max_dim", lang))
        self._spin_dim.set_value(config.max_image_dim)
        img_group.add(self._spin_dim)

        self._spin_quality = Adw.SpinRow.new_with_range(40, 100, 5)
        self._spin_quality.set_title(tr("row_jpeg_quality", lang))
        self._spin_quality.set_value(config.jpeg_quality)
        img_group.add(self._spin_quality)

        self._switch_crop_top = Adw.SwitchRow(
            title=tr("row_crop_top", lang),
            subtitle=tr("row_crop_top_sub", lang),
        )
        self._switch_crop_top.set_active(config.crop_top_enabled)
        img_group.add(self._switch_crop_top)

        self._spin_crop_top = Adw.SpinRow.new_with_range(0, 120, 4)
        self._spin_crop_top.set_title(tr("row_crop_top_px", lang))
        self._spin_crop_top.set_subtitle(tr("row_crop_top_px_sub", lang))
        self._spin_crop_top.set_value(config.crop_top_px)
        self._spin_crop_top.set_sensitive(config.crop_top_enabled)
        self._switch_crop_top.connect(
            "notify::active",
            lambda sw, _p: self._spin_crop_top.set_sensitive(sw.get_active()),
        )
        img_group.add(self._spin_crop_top)
        content.append(img_group)

        # WayVR native panel group
        wayvr_group = Adw.PreferencesGroup(title=tr("group_wayvr", lang))
        self._switch_sync = Adw.SwitchRow(
            title=tr("row_sync_panel", lang),
            subtitle=tr("row_sync_panel_sub", lang),
        )
        self._switch_sync.set_active(config.sync_wayvr_panel)
        wayvr_group.add(self._switch_sync)

        install_row = Adw.ActionRow(
            title=tr("row_install_panel", lang),
            subtitle=tr("row_install_panel_sub", lang),
        )
        btn_install_panel = Gtk.Button(label=tr("btn_install_panel", lang))
        btn_install_panel.set_valign(Gtk.Align.CENTER)
        btn_install_panel.connect("clicked", self._handle_install_panel)
        install_row.add_suffix(btn_install_panel)
        wayvr_group.add(install_row)

        self._spin_haptics_intensity = Adw.SpinRow.new_with_range(0.0, 1.0, 0.05)
        self._spin_haptics_intensity.set_digits(2)
        self._spin_haptics_intensity.set_title(tr("row_haptics_intensity", lang))
        self._spin_haptics_intensity.set_subtitle(tr("row_haptics_intensity_sub", lang))
        self._spin_haptics_intensity.set_value(config.haptics_intensity)
        wayvr_group.add(self._spin_haptics_intensity)

        self._spin_haptics_duration = Adw.SpinRow.new_with_range(0.05, 1.5, 0.05)
        self._spin_haptics_duration.set_digits(2)
        self._spin_haptics_duration.set_title(tr("row_haptics_duration", lang))
        self._spin_haptics_duration.set_value(config.haptics_duration)
        wayvr_group.add(self._spin_haptics_duration)

        self._panel_feedback = Gtk.Label(
            xalign=0.0,
            wrap=True,
            wrap_mode=Pango.WrapMode.WORD_CHAR,
            selectable=True,
        )
        self._panel_feedback.set_margin_top(6)
        self._panel_feedback.add_css_class("dim-label")
        wayvr_group.add(self._panel_feedback)
        content.append(wayvr_group)

        # System Prompt
        prompt_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        prompt_label = Gtk.Label(label=tr("prompt_heading", lang), xalign=0.0, hexpand=True)
        prompt_label.add_css_class("heading")
        prompt_header.append(prompt_label)

        btn_reset_prompt = Gtk.Button(label=tr("btn_reset_prompt", lang))
        btn_reset_prompt.connect("clicked", self._handle_reset_prompt)
        prompt_header.append(btn_reset_prompt)
        content.append(prompt_header)

        prompt_scroll = Gtk.ScrolledWindow()
        prompt_scroll.set_min_content_height(130)
        self._prompt_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self._prompt_view.get_buffer().set_text(config.system_prompt)
        prompt_scroll.set_child(self._prompt_view)
        content.append(prompt_scroll)

        scroll.set_child(content)
        toolbar_view.set_content(scroll)
        self.set_content(toolbar_view)

    def _selected_language(self) -> str:
        idx = self._combo_lang.get_selected()
        if 0 <= idx < len(LANG_OPTIONS):
            return LANG_OPTIONS[idx][0]
        return "auto"

    def _on_language_changed(self, _combo, _pspec) -> None:
        if not hasattr(self, "_prompt_view"):
            return
        buf = self._prompt_view.get_buffer()
        current = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        if is_default_prompt(current):
            buf.set_text(default_system_prompt(self._selected_language()))

    def _handle_reset_prompt(self, _btn) -> None:
        self._prompt_view.get_buffer().set_text(
            default_system_prompt(self._selected_language())
        )

    def _handle_install_panel(self, btn: Gtk.Button) -> None:
        lang = self._selected_language()
        btn.set_sensitive(False)
        self._panel_feedback.set_text(tr("installing_panel", lang))

        def worker() -> None:
            try:
                dst, reloaded = install_wayvr_panel(
                    self._config.wayvr_panel_name, language=lang
                )
                msg = (
                    tr("installed_reloaded", lang, dst=dst)
                    if reloaded
                    else tr("installed_manual", lang, dst=dst)
                )
            except Exception as exc:
                msg = tr("install_failed", lang, err=exc)
            GLib.idle_add(self._on_install_panel_done, btn, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _on_install_panel_done(self, btn: Gtk.Button, msg: str) -> bool:
        btn.set_sensitive(True)
        self._panel_feedback.set_text(msg)
        return False

    def _handle_save(self, _btn) -> None:
        buf = self._prompt_view.get_buffer()
        prompt_text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True).strip()

        self._config.language = self._selected_language()
        self._config.base_url = self._entry_base_url.get_text().strip()
        self._config.api_key = self._entry_api_key.get_text().strip()
        self._config.model = self._entry_model.get_text().strip()
        self._config.proxy_url = self._entry_proxy.get_text().strip()
        self._config.compress_image = self._switch_compress.get_active()
        self._config.max_image_dim = int(self._spin_dim.get_value())
        self._config.jpeg_quality = int(self._spin_quality.get_value())
        self._config.crop_top_enabled = self._switch_crop_top.get_active()
        self._config.crop_top_px = int(self._spin_crop_top.get_value())
        self._config.sync_wayvr_panel = self._switch_sync.get_active()
        self._config.haptics_intensity = round(float(self._spin_haptics_intensity.get_value()), 2)
        self._config.haptics_duration = round(float(self._spin_haptics_duration.get_value()), 2)
        if prompt_text:
            self._config.system_prompt = prompt_text

        save_config(self._config)
        self._on_saved()
        self.close()


class MainWindow(Adw.ApplicationWindow):
    """Main VR-friendly GTK4 window."""

    def __init__(self, app: "WayVRTranslatorApp") -> None:
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(860, 720)

        self._config: AppConfig = load_config()
        self._capturer = PortalPipeWireCapturer()
        self._history: list[HistoryEntry] = []
        self._history_idx: int = -1
        self._busy = False
        self._show_preview = False

        self._css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            self._css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        self._apply_css()

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(14)
        root.set_margin_end(14)

        # Top VR toolbar
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        toolbar.add_css_class("vr-toolbar")

        self._btn_capture = Gtk.Button()
        self._btn_capture.add_css_class("vr-primary-btn")
        self._btn_capture.set_hexpand(True)
        self._btn_capture.connect("clicked", lambda _b: self.trigger_capture())
        toolbar.append(self._btn_capture)

        self._btn_window = Gtk.Button()
        self._btn_window.connect("clicked", lambda _b: self.select_window(force_new=True))
        toolbar.append(self._btn_window)

        self._btn_preview = Gtk.ToggleButton()
        self._btn_preview.connect("toggled", self._on_toggle_preview)
        toolbar.append(self._btn_preview)

        btn_font_down = Gtk.Button(label="A-")
        btn_font_down.connect("clicked", lambda _b: self._change_font_size(-2))
        toolbar.append(btn_font_down)

        btn_font_up = Gtk.Button(label="A+")
        btn_font_up.connect("clicked", lambda _b: self._change_font_size(2))
        toolbar.append(btn_font_up)

        self._btn_settings = Gtk.Button()
        self._btn_settings.connect("clicked", self._open_settings)
        toolbar.append(self._btn_settings)

        root.append(toolbar)

        # Collapsible image preview
        self._preview_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._preview_frame.add_css_class("vr-card")
        self._preview_frame.set_visible(False)

        self._picture = Gtk.Picture()
        self._picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._picture.set_size_request(-1, 260)
        self._preview_frame.append(self._picture)
        root.append(self._preview_frame)

        # Main translation display
        text_card = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        text_card.add_css_class("vr-card")

        self._text_view = Gtk.TextView(
            editable=False,
            cursor_visible=False,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
        )
        self._text_view.set_top_margin(16)
        self._text_view.set_bottom_margin(16)
        self._text_view.set_left_margin(18)
        self._text_view.set_right_margin(18)
        self._text_view.add_css_class("vr-translation-view")
        text_card.set_child(self._text_view)
        root.append(text_card)

        # Bottom history & status bar
        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bottom.add_css_class("vr-toolbar")

        self._btn_prev = Gtk.Button()
        self._btn_prev.set_sensitive(False)
        self._btn_prev.connect("clicked", lambda _b: self.navigate_history(-1))
        bottom.append(self._btn_prev)

        self._lbl_counter = Gtk.Label(label="0 / 0")
        self._lbl_counter.set_width_chars(7)
        bottom.append(self._lbl_counter)

        self._btn_next = Gtk.Button()
        self._btn_next.set_sensitive(False)
        self._btn_next.connect("clicked", lambda _b: self.navigate_history(1))
        bottom.append(self._btn_next)

        spacer = Gtk.Box(hexpand=True)
        bottom.append(spacer)

        self._lbl_status = Gtk.Label()
        self._lbl_status.set_ellipsize(Pango.EllipsizeMode.END)
        self._lbl_status.add_css_class("vr-status")
        bottom.append(self._lbl_status)

        root.append(bottom)
        self.set_content(root)
        self._apply_language()
        self._set_status(self._t("status_unbound"))
        self.connect("close-request", self._on_close)

    def _t(self, key: str, **kwargs) -> str:
        return tr(key, self._config.language, **kwargs)

    def _apply_language(self) -> None:
        self._btn_capture.set_label(
            self._t("btn_translating") if self._busy else self._t("btn_capture")
        )
        self._btn_window.set_label(self._t("btn_window"))
        self._btn_preview.set_label(self._t("btn_preview"))
        self._btn_settings.set_label(self._t("btn_settings"))
        self._btn_prev.set_label(self._t("btn_prev"))
        self._btn_next.set_label(self._t("btn_next"))
        if not self._history:
            self._set_text(self._t("welcome_text"))

    def _apply_css(self) -> None:
        self._css_provider.load_from_data(_build_css(self._config.font_size))

    def _set_text(self, text: str) -> None:
        self._text_view.get_buffer().set_text(text)

    def _set_status(self, status: str) -> None:
        self._lbl_status.set_text(status)

    def _change_font_size(self, delta: int) -> None:
        self._config.font_size = max(14, min(38, self._config.font_size + delta))
        save_config(self._config)
        self._apply_css()

    def _open_settings(self, _btn) -> None:
        dlg = SettingsDialog(self, self._config, on_saved=self._on_settings_saved)
        dlg.present()

    def _on_settings_saved(self) -> None:
        self._apply_language()
        self._set_status(self._t("status_saved"))

    def _on_toggle_preview(self, btn: Gtk.ToggleButton) -> None:
        self._show_preview = btn.get_active()
        self._preview_frame.set_visible(self._show_preview and self._history_idx >= 0)
        if self._config.sync_wayvr_panel:
            threading.Thread(
                target=push_panel_update,
                args=(self._config.wayvr_panel_name,),
                kwargs={"show_image": self._show_preview},
                daemon=True,
            ).start()

    def toggle_preview_external(self) -> None:
        self._btn_preview.set_active(not self._btn_preview.get_active())

    def select_window(self, force_new: bool = False) -> None:
        if self._busy:
            return
        self._set_busy(True, self._t("status_waiting_auth"))

        token = "" if force_new else self._config.restore_token

        def worker() -> None:
            try:
                new_token = self._capturer.connect(restore_token=token)
                if new_token != self._config.restore_token:
                    self._config.restore_token = new_token
                    save_config(self._config)
                GLib.idle_add(self._on_window_connected, None)
            except Exception as exc:
                GLib.idle_add(self._on_window_connected, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_window_connected(self, err: str | None) -> bool:
        self._set_busy(False)
        if err:
            self._set_status(self._t("status_connect_failed", err=err))
        else:
            self._set_status(self._t("status_connected"))
        return False

    def trigger_capture(self) -> None:
        if self._busy:
            return
        self._set_busy(True, self._t("status_capturing"))
        if self._config.sync_wayvr_panel:
            threading.Thread(
                target=push_panel_update,
                args=(self._config.wayvr_panel_name,),
                kwargs={"status": self._t("panel_status_translating")},
                daemon=True,
            ).start()

        def set_stage(key: str) -> None:
            GLib.idle_add(self._set_status, self._t(key))

        def worker() -> None:
            t0 = time.monotonic()
            try:
                if not self._capturer.is_connected:
                    set_stage("status_stage_portal")
                    new_token = self._capturer.connect(
                        restore_token=self._config.restore_token
                    )
                    if new_token != self._config.restore_token:
                        self._config.restore_token = new_token
                        save_config(self._config)

                set_stage("status_stage_frame")
                ts = time.strftime("%H:%M:%S")
                out_path = get_cache_dir() / f"capture_{int(time.time() * 1000)}.png"
                crop_px = (
                    self._config.crop_top_px if self._config.crop_top_enabled else 0
                )
                self._capturer.grab_to_png(out_path, crop_top_px=crop_px)

                set_stage("status_stage_api")
                result_text = translate_image(out_path, self._config)
                elapsed = time.monotonic() - t0
                entry = HistoryEntry(
                    timestamp=ts,
                    image_path=out_path,
                    translation=result_text,
                    elapsed_sec=elapsed,
                )
                GLib.idle_add(self._on_capture_done, entry, None)
            except (CaptureError, TranslationError, Exception) as exc:
                GLib.idle_add(self._on_capture_done, None, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_capture_done(self, entry: HistoryEntry | None, err: str | None) -> bool:
        self._set_busy(False)
        if err or entry is None:
            msg = err or "Unknown error"
            self._set_status(self._t("status_failed"))
            self._set_text(self._t("error_prefix", msg=msg))
            if self._config.sync_wayvr_panel:
                threading.Thread(
                    target=push_panel_update,
                    args=(self._config.wayvr_panel_name,),
                    kwargs={
                        "status": self._t("panel_status_failed"),
                        "text": self._t("panel_error", msg=msg),
                    },
                    daemon=True,
                ).start()
            return False

        self._history.append(entry)
        if len(self._history) > self._config.max_history:
            removed = self._history.pop(0)
            for p in (
                removed.image_path,
                removed.image_path.with_name(f"{removed.image_path.stem}_wayvr.png"),
            ):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
        self._history_idx = len(self._history) - 1
        self._render_current_entry(sync_haptics=True)
        return False

    def navigate_history(self, delta: int) -> None:
        if not self._history:
            return
        new_idx = max(0, min(len(self._history) - 1, self._history_idx + delta))
        if new_idx == self._history_idx:
            return
        self._history_idx = new_idx
        self._render_current_entry(sync_haptics=False)

    def _render_current_entry(self, sync_haptics: bool = False) -> None:
        total = len(self._history)
        if self._history_idx < 0 or self._history_idx >= total:
            self._lbl_counter.set_text("0 / 0")
            self._btn_prev.set_sensitive(False)
            self._btn_next.set_sensitive(False)
            return

        entry = self._history[self._history_idx]
        self._set_text(entry.translation)
        self._picture.set_filename(str(entry.image_path))
        self._preview_frame.set_visible(self._show_preview)

        self._lbl_counter.set_text(f"{self._history_idx + 1} / {total}")
        self._btn_prev.set_sensitive(self._history_idx > 0)
        self._btn_next.set_sensitive(self._history_idx < total - 1)
        status = f"{entry.timestamp} · {entry.elapsed_sec:.1f}s"
        self._set_status(status)

        if self._config.sync_wayvr_panel:
            def _push_async() -> None:
                try:
                    preview_img = _make_wayvr_preview(entry.image_path)
                except Exception:
                    preview_img = entry.image_path
                push_panel_update(
                    self._config.wayvr_panel_name,
                    status=f"{self._history_idx + 1}/{total} · {entry.elapsed_sec:.1f}s",
                    text=entry.translation,
                    image_path=preview_img,
                    show_image=self._show_preview,
                    haptics=sync_haptics,
                    haptics_intensity=self._config.haptics_intensity,
                    haptics_duration=self._config.haptics_duration,
                )

            threading.Thread(target=_push_async, daemon=True).start()

    def _set_busy(self, busy: bool, status: str | None = None) -> None:
        self._busy = busy
        self._btn_capture.set_sensitive(not busy)
        self._btn_window.set_sensitive(not busy)
        self._btn_capture.set_label(
            self._t("btn_translating") if busy else self._t("btn_capture")
        )
        if status is not None:
            self._set_status(status)

    def _on_close(self, _win) -> bool:
        self._capturer.close()
        app = self.get_application()
        if app is not None:
            app.quit()
        return False


class WayVRTranslatorApp(Adw.Application):
    """Single-instance Adwaita application supporting --trigger CLI actions."""

    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._win: MainWindow | None = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)

    def _ensure_window(self) -> MainWindow:
        if self._win is None:
            self._win = MainWindow(self)
        return self._win

    def do_activate(self) -> None:
        win = self._ensure_window()
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        args = command_line.get_arguments()[1:]

        if "--install-wayvr-panel" in args:
            cfg = load_config()
            dst, reloaded = install_wayvr_panel(
                cfg.wayvr_panel_name, language=cfg.language
            )
            command_line.do_print_literal(
                f"Installed WayVR panel to {dst} (reloaded={reloaded})\n"
            )
            return 0

        if "--trigger" in args:
            idx = args.index("--trigger")
            action = args[idx + 1] if idx + 1 < len(args) else "capture"
            win = self._ensure_window()
            if action == "capture":
                win.trigger_capture()
            elif action == "prev":
                win.navigate_history(-1)
            elif action == "next":
                win.navigate_history(1)
            elif action == "toggle-preview":
                win.toggle_preview_external()
            return 0

        self.activate()
        return 0
