"""Helper for installing the WayVR custom panel XML template."""

from __future__ import annotations

import os
from pathlib import Path

from .i18n import tr
from .wayvr_ipc import WayVRIPCClient, WayVRIPCError


def get_bundled_panel_xml() -> Path:
    # Installed inside Flatpak at /app/share/wayvr-translator/wayvr/panel.xml
    flatpak_path = Path("/app/share/wayvr-translator/wayvr/panel.xml")
    if flatpak_path.is_file():
        return flatpak_path
    # Fallback to repository layout for unit tests
    return Path(__file__).resolve().parents[2] / "data" / "wayvr" / "panel.xml"


def get_wayvr_gui_dir(panel_name: str = "wayvr-translator") -> Path:
    # WayVR scans ~/.config/wayvr/theme/gui/<panel_name>/panel.xml
    # (exposed inside Flatpak via --filesystem=xdg-config/wayvr:create).
    host_cfg = Path(os.environ.get("HOME", str(Path.home()))) / ".config" / "wayvr"
    return host_cfg / "theme" / "gui" / panel_name


def render_panel_xml(language: str = "auto") -> str:
    src = get_bundled_panel_xml()
    if not src.is_file():
        raise FileNotFoundError(f"Missing panel template: {src}")

    content = src.read_text(encoding="utf-8")
    replacements = {
        'text="截屏翻译"': f'text="{tr("xml_capture", language)}"',
        'text="原图"': f'text="{tr("xml_preview", language)}"',
        'text="上一条"': f'text="{tr("xml_prev", language)}"',
        'text="下一条"': f'text="{tr("xml_next", language)}"',
        'text="就绪"': f'text="{tr("xml_ready", language)}"',
        'text="点击上方「截屏翻译」开始捕获并翻译游戏画面。"': f'text="{tr("xml_initial", language)}"',
    }
    for old, new in replacements.items():
        content = content.replace(old, new)
    return content


def install_wayvr_panel(
    panel_name: str = "wayvr-translator",
    language: str = "auto",
) -> tuple[Path, bool]:
    """Write localized panel.xml into WayVR's gui folder and reload if WayVR is running.

    Returns (installed_path, reloaded_via_ipc).
    """
    content = render_panel_xml(language)

    dst_dir = get_wayvr_gui_dir(panel_name)
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / "panel.xml"
    dst.write_text(content, encoding="utf-8")

    reloaded = False
    try:
        with WayVRIPCClient() as client:
            client.panel_reload(panel_name)
        reloaded = True
    except WayVRIPCError:
        reloaded = False

    return dst, reloaded
