# WayVR Translator

[English](README.md) | **简体中文**

专为 **[WayVR](https://github.com/wayvr-org/wayvr)** 与 **KDE Plasma (Wayland)** 打造的 Flatpak 原生 VR 实时截屏翻译工具。

无需摘下头显、无需切出游戏窗口，即可在 VR 视野内一键截屏并查看游戏菜单、教程和场景告示牌的中文翻译。

![H3VR 游戏内悬浮翻译效果](docs/screenshots/in-vr-h3vr.jpg)

---

## 界面预览

| 独立面板（中文） | 设置弹窗（中文） |
| :---: | :---: |
| ![主界面](docs/screenshots/main-zh.png) | ![设置页](docs/screenshots/settings-zh.png) |

---

## 核心特性

- **后台无感抓窗（不抢焦点）**：基于 XDG Desktop Portal（`ScreenCast` + `restore_token` 持久化授权）与 GStreamer `pipewiresrc` 直接捕获游戏窗口（如 H3VR），内存常驻缓冲最新一帧，静止菜单画面也能即时抓帧。
- **双前端协同**：
  - **独立 Wayland 面板（GTK4 + Libadwaita）**：深色高对比度 VR 专用大字界面，提供大号操作按钮、字号调节、可折叠原图预览、历史记录翻页与内置设置弹窗。
  - **WayVR 原生 Custom Panel（`panel.xml` + `wayvr-ipc`）**：支持一键安装到 `~/.config/wayvr/theme/gui/wayvr-translator/panel.xml`，直接在 WayVR 原生悬浮面板上触发截屏、切换原图和翻看历史，自动生成等比 `640×360` 预览图，并支持可调强弱与时长的双手柄震动反馈。
- **通用视觉大模型 API**：采用标准 OpenAI 兼容 `/chat/completions` 接口（默认预设 Google Gemini 官方兼容端点与 `gemini-3.5-flash-lite`），同时兼容 OpenAI、OpenRouter、各类中转站及本地视觉模型。
- **自动系统代理与图片优化**：
  - 使用 `libsoup3`（`Soup 3.0`）自动继承 Flatpak / KDE 系统代理（支持 HTTP / HTTPS / SOCKS5），也支持在设置中手动指定代理地址。
  - 发送给大模型前自动缩放并压缩为 JPEG（默认长边 ≤ `1600px`，质量 `85`），显著降低响应延迟。
  - 支持可选的「裁剪顶部窗口标题栏」开关（默认关闭，开启后默认裁掉 `36px`）。
- **零额外依赖、免编译**：100% 纯 Python，完全复用 `org.gnome.Platform//51` 内置组件（GTK4、Libadwaita、GStreamer `pipewiresrc`、`GdkPixbuf`、`libsoup3`）。

---

## 安装（Flatpak）

### 方式一：直接下载 Release 安装包（推荐）

从 [Releases](../../releases) 页面下载最新的 `wayvr-translator-*-x86_64.flatpak`，执行：

```bash
flatpak install --user ./wayvr-translator-*-x86_64.flatpak
```

*（可选）校验发布包的构建设明（GitHub Attestation 与 SLSA Build L3）：*

```bash
# GitHub Artifact Attestation
gh attestation verify ./wayvr-translator-*-x86_64.flatpak -R AceDroidX/wayvr-translator

# SLSA v1.0 Build L3 Provenance（.intoto.jsonl）
slsa-verifier verify-artifact ./wayvr-translator-*-x86_64.flatpak \
  --provenance-path ./wayvr-translator-*-x86_64.flatpak.intoto.jsonl \
  --source-uri github.com/AceDroidX/wayvr-translator
```

### 方式二：本地源码构建

确保系统已通过 Flathub 安装 `org.flatpak.Builder`，然后执行：

```bash
./build-flatpak.sh
```

脚本会自动完成构建，并将 `io.github.acedroidx.WayVRTranslator` 安装到当前用户（`--user`）。

---

## 使用说明

> **首次准备**：启动一次应用，点击右上角 **⚙ 设置** 填入视觉大模型 **API Key**，并点击 **🪟 选择窗口** 选中目标游戏窗口（授权会通过 `restore_token` 自动保存）。

完成首次准备后，以下 **三种使用方式** 可任选其一，也可以自由组合使用：

### 方式 A：在 WayVR Dashboard 应用列表直接启动（推荐）

在 VR 中打开 **WayVR Dashboard**，在应用列表中找到 **WayVR Translator** 直接启动，即可作为独立的 VR 悬浮面板使用。

随时点击 **📸 截屏翻译** 后台无感抓帧，支持切换 **🖼️ 原图**、缩放字号（`A-` / `A+`）和翻看历史记录（`◀ 上一条` / `下一条 ▶`）。

*（也可以在桌面或终端里通过 `flatpak run io.github.acedroidx.WayVRTranslator` 启动同一面板。）*

### 方式 B：WayVR 原生 Custom Panel（`panel.xml` + `wayvr-ipc`）

直接使用 WayVR 原生渲染的悬浮面板，无需单独打开 GTK 窗口：

- 在应用内点击 **⚙ 设置 → 一键安装**（或执行 `flatpak run io.github.acedroidx.WayVRTranslator --install-wayvr-panel`），将模板写入 `~/.config/wayvr/theme/gui/wayvr-translator/panel.xml`；
- 打开 **WayVR Dashboard → Settings（设置）→ Overlays（覆盖层）→ Custom Overlays（自定义覆盖层）**，勾选 **`wayvr-translator`**；
- 直接点击原生面板上的按钮即可截屏翻译、开关原图或翻看历史。

### 方式 C：命令行遥控触发（手腕按钮 / 手柄快捷键 / 全局快捷键）

应用采用单实例模式，你可以把以下命令绑定到 WayVR 手腕 Watch 按钮、手柄动作或 KDE 全局快捷键，后台静默转发给主实例执行：

```bash
flatpak run io.github.acedroidx.WayVRTranslator --trigger capture         # 截屏并翻译
flatpak run io.github.acedroidx.WayVRTranslator --trigger toggle-preview  # 开关原图预览
flatpak run io.github.acedroidx.WayVRTranslator --trigger prev            # 历史上一条
flatpak run io.github.acedroidx.WayVRTranslator --trigger next            # 历史下一条
```

---

## 配置文件路径

配置默认保存在 Flatpak 标准 XDG 配置目录（权限 `0600`）：

```text
~/.var/app/io.github.acedroidx.WayVRTranslator/config/wayvr-translator/config.json
```

也支持通过环境变量提供 API Key：`WAYVR_TRANSLATOR_API_KEY`、`GEMINI_API_KEY`、`OPENAI_API_KEY`。

---

## 在 Flatpak 内运行测试

```bash
flatpak run --command=python3 io.github.acedroidx.WayVRTranslator \
  -m unittest discover -s /app/share/wayvr-translator/tests -v
```
