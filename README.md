# WayVR Translator

**English** | [简体中文](README.zh-CN.md)

A Flatpak-native, real-time VR screenshot translator for Linux / Wayland, designed for **[WayVR](https://github.com/wayvr-org/wayvr)** and **KDE Plasma (Wayland)**.

Translate in-game menus, tutorials, and signs without taking off your headset or stealing focus from your VR game.

![In-VR Translation in H3VR](docs/screenshots/in-vr-h3vr.jpg)

---

## Screenshots

| Standalone Panel (English) | Settings Dialog (English) |
| :---: | :---: |
| ![Main Window](docs/screenshots/main-en.png) | ![Settings](docs/screenshots/settings-en.png) |

---

## Features

- **Background Window Capture (No Focus Stealing)**: Uses XDG Desktop Portal (`ScreenCast` + persistent `restore_token`) and GStreamer `pipewiresrc` to capture your game window (e.g., H3VR) in the background. Keeps the latest frame in memory so static menus never time out.
- **Dual VR Frontends**:
  - **Standalone Wayland Panel (GTK4 + Libadwaita)**: Dark high-contrast VR-friendly UI with large buttons, adjustable font size, collapsible screenshot preview, history navigation, and a built-in Settings dialog.
  - **WayVR Native Custom Panel (`panel.xml` + `wayvr-ipc`)**: One-click installation to `~/.config/wayvr/theme/gui/wayvr-translator/panel.xml`. Triggers capture/history/preview directly from WayVR's native overlay, pushes letterboxed `640×360` previews, and provides configurable dual-controller haptic feedback.
- **OpenAI-Compatible Vision LLM API**: Works with Google Gemini's official OpenAI-compatible endpoint (defaults to `gemini-3.5-flash-lite`), OpenAI, OpenRouter, custom proxies, and local vision models.
- **Built-in System Proxy & Image Optimization**:
  - Uses `libsoup3` (`Soup 3.0`) to automatically inherit Flatpak / desktop system proxy settings (HTTP/HTTPS/SOCKS5), with an optional manual proxy override.
  - Automatically downscales and JPEG-compresses screenshots (default max edge `1600px`, quality `85`) before sending to the API for faster responses.
  - Optional top titlebar crop (disabled by default; default height `36px`) to strip server-side window decorations.
- **Zero External Build Dependencies**: 100% pure Python built directly on `org.gnome.Platform//51` (includes GTK4, Libadwaita, GStreamer `pipewiresrc`, `GdkPixbuf`, and `libsoup3`).

---

## Install (Flatpak)

### Option 1: Download Prebuilt `.flatpak` from Releases

Download the latest `wayvr-translator-*-x86_64.flatpak` from the [Releases](../../releases) page and install it:

```bash
flatpak install --user ./wayvr-translator-*-x86_64.flatpak
```

*(Optional) Verify build provenance (GitHub Attestation & SLSA Build L3):*

```bash
# GitHub Artifact Attestation
gh attestation verify ./wayvr-translator-*-x86_64.flatpak -R AceDroidX/wayvr-translator

# SLSA v1.0 Build L3 Provenance (.intoto.jsonl)
slsa-verifier verify-artifact ./wayvr-translator-*-x86_64.flatpak \
  --provenance-path ./wayvr-translator-*-x86_64.flatpak.intoto.jsonl \
  --source-uri github.com/AceDroidX/wayvr-translator
```

### Option 2: Build from Source

Make sure `org.flatpak.Builder` is installed from Flathub, then run:

```bash
./build-flatpak.sh
```

This builds and installs `io.github.acedroidx.WayVRTranslator` for the current user (`--user`).

---

## Usage

> **First-time setup:** Launch the app once, open **⚙ Settings** to enter your Vision LLM **API Key**, and click **🪟 Window** to select your target game window (saved automatically via `restore_token`).

After setup, you can use **WayVR Translator** in any of the following **three ways** (individually or combined):

### Option A: Standalone Wayland Panel in WayVR (Recommended)

Open **WayVR Dashboard** inside VR, find **WayVR Translator** in the application list, and launch it directly as a floating VR panel.

Click **📸 Capture** anytime to grab a frame in the background, toggle **🖼️ Preview**, adjust font size (`A-` / `A+`), or browse history (`◀ Prev` / `Next ▶`).

*(You can also launch the same panel from a terminal or desktop launcher with `flatpak run io.github.acedroidx.WayVRTranslator`.)*

### Option B: WayVR Native Custom Panel (`panel.xml` + `wayvr-ipc`)

Use WayVR's own native `wgui` overlay instead of a separate Wayland window:

- In **⚙ Settings**, click **Install** under *WayVR Native Custom Panel* (or run `flatpak run io.github.acedroidx.WayVRTranslator --install-wayvr-panel`) to write `~/.config/wayvr/theme/gui/wayvr-translator/panel.xml`.
- In **WayVR Dashboard**, go to **Settings → Overlays → Custom Overlays** and enable **`wayvr-translator`**.
- Click the buttons directly on the native panel to capture, toggle the preview image, or browse history.

### Option C: CLI Triggers (Watch Buttons / Controller Bindings / Shortcuts)

Because the app is single-instance, you can bind these commands directly to WayVR watch buttons, controller bindings, or desktop global shortcuts:

```bash
flatpak run io.github.acedroidx.WayVRTranslator --trigger capture
flatpak run io.github.acedroidx.WayVRTranslator --trigger toggle-preview
flatpak run io.github.acedroidx.WayVRTranslator --trigger prev
flatpak run io.github.acedroidx.WayVRTranslator --trigger next
```

---

## Configuration

Settings are stored inside the Flatpak XDG config directory:

```text
~/.var/app/io.github.acedroidx.WayVRTranslator/config/wayvr-translator/config.json
```

Environment variable fallbacks for the API key are also supported: `WAYVR_TRANSLATOR_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`.

---

## Running Tests (Inside Flatpak)

```bash
flatpak run --command=python3 io.github.acedroidx.WayVRTranslator \
  -m unittest discover -s /app/share/wayvr-translator/tests -v
```
