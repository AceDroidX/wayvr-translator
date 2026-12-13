"""Lightweight English / Simplified Chinese i18n for WayVR Translator."""

from __future__ import annotations

import locale
import os

LANG_OPTIONS: list[tuple[str, str]] = [
    ("auto", "Auto / 跟随系统"),
    ("zh", "简体中文"),
    ("en", "English"),
]

DEFAULT_PROMPT_ZH = (
    "你是一个 VR 游戏实时界面翻译助手。请识别截图中的所有可见文字"
    "（包括菜单、按钮、教程提示、告示牌、HUD 等），并翻译为简洁自然的中文。\n"
    "要求：\n"
    "1. 按画面区域分点输出，保留按钮或关键术语的英文原文（如：NEXT → 下一页）。\n"
    "2. 如果画面中有被裁切的不完整文字，简单注明即可，不要臆造。\n"
    "3. 直接输出翻译结果，不要寒暄或多余解释。"
)

DEFAULT_PROMPT_EN = (
    "You are a real-time VR game UI translator. Identify all visible text in the "
    "screenshot (menus, buttons, tutorials, signs, HUD, etc.) and translate it into "
    "concise, natural English.\n"
    "Rules:\n"
    "1. Organize output by visual region and keep original button/key labels when helpful.\n"
    "2. If text is partially cut off, note it briefly without guessing.\n"
    "3. Output only the translation with no filler or extra commentary."
)

STRINGS: dict[str, dict[str, str]] = {
    "zh": {
        "btn_capture": "📸 截屏翻译",
        "btn_translating": "⏳ 翻译中...",
        "btn_window": "🪟 选择窗口",
        "btn_preview": "🖼️ 原图",
        "btn_settings": "⚙ 设置",
        "btn_prev": "◀ 上一条",
        "btn_next": "下一条 ▶",
        "status_unbound": "未绑定窗口",
        "status_saved": "配置已保存",
        "status_waiting_auth": "正在等待窗口授权...",
        "status_connect_failed": "连接失败：{err}",
        "status_connected": "已连接 PipeWire（后台无感抓窗就绪）",
        "status_capturing": "正在抓帧并翻译...",
        "status_stage_portal": "1/3 正在连接窗口 (Portal)...",
        "status_stage_frame": "2/3 正在获取 PipeWire 画面帧...",
        "status_stage_api": "3/3 正在调用视觉大模型翻译...",
        "status_failed": "翻译失败",
        "error_prefix": "错误：\n{msg}",
        "panel_status_translating": "翻译中...",
        "panel_status_failed": "失败",
        "panel_error": "错误：{msg}",
        "welcome_text": (
            "欢迎使用 WayVR Translator！\n\n"
            "1. 首次使用请点击右上角「⚙ 设置」填写 API Key。\n"
            "2. 点击「🪟 选择窗口」选中目标游戏（如 H3VR）。\n"
            "3. 之后随时点击「📸 截屏翻译」，后台 PipeWire 将无感抓帧并显示翻译结果。"
        ),
        "settings_title": "设置 — WayVR Translator",
        "settings_save": "保存",
        "group_general": "通用",
        "row_language": "界面语言 (Language)",
        "row_language_sub": "切换后立即生效（WayVR 原生面板需重新点一次安装）",
        "group_api": "视觉大模型 API（OpenAI 兼容格式）",
        "row_base_url": "Base URL",
        "row_api_key": "API Key",
        "row_model": "模型名 (Model)",
        "row_proxy": "代理地址（留空自动跟随系统代理）",
        "group_image": "图片优化与裁剪",
        "row_compress": "发送前压缩为 JPEG",
        "row_compress_sub": "显著提升翻译速度（默认长边 ≤ 1600px，质量 85）",
        "row_max_dim": "最大边长 (px)",
        "row_jpeg_quality": "JPEG 质量",
        "row_crop_top": "裁剪顶部窗口标题栏",
        "row_crop_top_sub": "开启后将在抓帧时自动裁去窗口顶部区域",
        "row_crop_top_px": "裁剪顶部高度 (px)",
        "row_crop_top_px_sub": "KDE 标题栏默认建议 36px，可按屏幕缩放微调",
        "group_wayvr": "WayVR 原生 Custom Panel（路线 1）",
        "row_sync_panel": "同步推送结果到 WayVR 原生面板",
        "row_sync_panel_sub": "通过 wayvr-ipc 自动更新原生面板文字、原图与手柄震动",
        "row_install_panel": "安装 / 更新 WayVR 原生面板模板",
        "row_install_panel_sub": "写入 ~/.config/wayvr/theme/gui/wayvr-translator/panel.xml",
        "btn_install_panel": "一键安装",
        "row_haptics_intensity": "手柄震动强度",
        "row_haptics_intensity_sub": "翻译完成时触发双手柄震动（0 表示关闭）",
        "row_haptics_duration": "手柄震动时长 (秒)",
        "installing_panel": "正在写入 panel.xml...",
        "installed_reloaded": "已安装到：{dst}（已通过 IPC 热重载）",
        "installed_manual": "已安装到：{dst}（请在 WayVR 的 Settings → Overlays → Custom Overlays 勾选或重载 wayvr-translator）",
        "install_failed": "安装失败：{err}",
        "prompt_heading": "翻译系统提示词 (System Prompt)",
        "btn_reset_prompt": "恢复默认",
        "user_prompt_text": "请识别并翻译这张游戏截图中的所有可见文字。",
        # WayVR native panel XML strings
        "xml_capture": "截屏翻译",
        "xml_preview": "原图",
        "xml_prev": "上一条",
        "xml_next": "下一条",
        "xml_ready": "就绪",
        "xml_initial": "点击上方「截屏翻译」开始捕获并翻译游戏画面。",
    },
    "en": {
        "btn_capture": "📸 Capture",
        "btn_translating": "⏳ Translating...",
        "btn_window": "🪟 Window",
        "btn_preview": "🖼️ Preview",
        "btn_settings": "⚙ Settings",
        "btn_prev": "◀ Prev",
        "btn_next": "Next ▶",
        "status_unbound": "No window selected",
        "status_saved": "Settings saved",
        "status_waiting_auth": "Waiting for window selection...",
        "status_connect_failed": "Connection failed: {err}",
        "status_connected": "PipeWire connected (ready)",
        "status_capturing": "Capturing and translating...",
        "status_stage_portal": "1/3 Connecting window (Portal)...",
        "status_stage_frame": "2/3 Grabbing PipeWire frame...",
        "status_stage_api": "3/3 Calling Vision LLM...",
        "status_failed": "Translation failed",
        "error_prefix": "Error:\n{msg}",
        "panel_status_translating": "Working...",
        "panel_status_failed": "Error",
        "panel_error": "Error: {msg}",
        "welcome_text": (
            "Welcome to WayVR Translator!\n\n"
            "1. Click '⚙ Settings' in the top-right to enter your API Key.\n"
            "2. Click '🪟 Window' to select your target game window (e.g., H3VR).\n"
            "3. Click '📸 Capture' anytime to grab a frame in the background and translate it."
        ),
        "settings_title": "Settings — WayVR Translator",
        "settings_save": "Save",
        "group_general": "General",
        "row_language": "Language / 界面语言",
        "row_language_sub": "Applies immediately (re-install WayVR panel to update panel labels)",
        "group_api": "Vision LLM API (OpenAI-Compatible)",
        "row_base_url": "Base URL",
        "row_api_key": "API Key",
        "row_model": "Model",
        "row_proxy": "Proxy URL (leave blank to use system proxy)",
        "group_image": "Image Optimization & Cropping",
        "row_compress": "Compress to JPEG before upload",
        "row_compress_sub": "Speeds up translation (default max edge 1600px, quality 85)",
        "row_max_dim": "Max image edge (px)",
        "row_jpeg_quality": "JPEG quality",
        "row_crop_top": "Crop top window titlebar",
        "row_crop_top_sub": "Strip server-side window titlebar when capturing",
        "row_crop_top_px": "Top crop height (px)",
        "row_crop_top_px_sub": "Recommended ~36px for KDE titlebars; adjust for your DPI",
        "group_wayvr": "WayVR Native Custom Panel",
        "row_sync_panel": "Sync results to WayVR native panel",
        "row_sync_panel_sub": "Push text, preview image, and haptics via wayvr-ipc",
        "row_install_panel": "Install / Update WayVR Native Panel",
        "row_install_panel_sub": "Writes ~/.config/wayvr/theme/gui/wayvr-translator/panel.xml",
        "btn_install_panel": "Install",
        "row_haptics_intensity": "Controller haptics intensity",
        "row_haptics_intensity_sub": "Vibrate both controllers when done (0 to disable)",
        "row_haptics_duration": "Controller haptics duration (s)",
        "installing_panel": "Writing panel.xml...",
        "installed_reloaded": "Installed to: {dst} (reloaded via IPC)",
        "installed_manual": "Installed to: {dst} (enable/reload wayvr-translator in WayVR Settings → Overlays → Custom Overlays)",
        "install_failed": "Install failed: {err}",
        "prompt_heading": "Translation System Prompt",
        "btn_reset_prompt": "Reset Default",
        "user_prompt_text": "Identify and translate all visible text in this game screenshot.",
        # WayVR native panel XML strings
        "xml_capture": "Translate",
        "xml_preview": "Image",
        "xml_prev": "Prev",
        "xml_next": "Next",
        "xml_ready": "Ready",
        "xml_initial": "Click 'Translate' above to capture and translate the game window.",
    },
}


def resolve_language(setting: str = "auto") -> str:
    val = (setting or "auto").strip().lower()
    if val in ("zh", "en"):
        return val

    for env_key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        loc = os.environ.get(env_key, "")
        if loc:
            return "zh" if loc.lower().startswith("zh") else "en"

    try:
        sys_loc = locale.getlocale()[0] or ""
        if sys_loc.lower().startswith("zh"):
            return "zh"
    except Exception:
        pass
    return "en"


def default_system_prompt(setting: str = "auto") -> str:
    return DEFAULT_PROMPT_ZH if resolve_language(setting) == "zh" else DEFAULT_PROMPT_EN


def is_default_prompt(text: str) -> bool:
    stripped = text.strip()
    return stripped in (DEFAULT_PROMPT_ZH.strip(), DEFAULT_PROMPT_EN.strip())


def tr(key: str, setting: str = "auto", **kwargs) -> str:
    lang = resolve_language(setting)
    template = STRINGS.get(lang, STRINGS["en"]).get(key) or STRINGS["en"].get(key, key)
    return template.format(**kwargs) if kwargs else template
