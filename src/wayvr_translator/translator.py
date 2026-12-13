"""OpenAI-compatible Vision LLM translation client using libsoup3 (auto system proxy)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from .config import AppConfig
from .i18n import tr


class TranslationError(RuntimeError):
    """Raised when image preparation or Vision LLM API call fails."""


def prepare_image_bytes(
    image_path: str | Path,
    *,
    compress: bool = True,
    max_dim: int = 1600,
    jpeg_quality: int = 85,
) -> tuple[bytes, str]:
    """Load an image and optionally downscale + JPEG-compress it via GdkPixbuf."""
    path = Path(image_path)
    if not path.is_file():
        raise TranslationError(f"截图文件不存在：{path}")

    if compress:
        try:
            import gi

            gi.require_version("GdkPixbuf", "2.0")
            from gi.repository import GdkPixbuf

            pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(path))
            width = pixbuf.get_width()
            height = pixbuf.get_height()
            if max_dim > 0 and max(width, height) > max_dim:
                scale = max_dim / float(max(width, height))
                new_w = max(1, int(round(width * scale)))
                new_h = max(1, int(round(height * scale)))
                pixbuf = pixbuf.scale_simple(
                    new_w, new_h, GdkPixbuf.InterpType.BILINEAR
                )

            ok, buf = pixbuf.save_to_bufferv(
                "jpeg",
                ["quality"],
                [str(max(10, min(100, int(jpeg_quality))))],
            )
            if ok and buf:
                return bytes(buf), "image/jpeg"
        except Exception:
            pass

    raw = path.read_bytes()
    suffix = path.suffix.lower()
    mime = "image/jpeg" if suffix in (".jpg", ".jpeg") else "image/png"
    return raw, mime


def build_chat_payload(
    image_bytes: bytes,
    mime_type: str,
    config: AppConfig,
) -> dict:
    b64 = base64.b64encode(image_bytes).decode("ascii")
    return {
        "model": config.model,
        "messages": [
            {"role": "system", "content": config.system_prompt},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": tr("user_prompt_text", config.language),
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                    },
                ],
            },
        ],
    }


def _http_post_json(
    endpoint: str,
    body: bytes,
    api_key: str,
    *,
    proxy_url: str = "",
    timeout: float = 45.0,
) -> tuple[int, bytes]:
    """Send JSON POST via libsoup3, inheriting Flatpak/KDE system proxy automatically."""
    import gi

    gi.require_version("Gio", "2.0")
    gi.require_version("GLib", "2.0")
    gi.require_version("Soup", "3.0")
    from gi.repository import Gio, GLib, Soup

    session = Soup.Session()
    session.set_timeout(max(5, int(round(timeout))))
    session.set_user_agent("wayvr-translator/0.1.0")

    proxy = proxy_url.strip()
    if proxy:
        session.set_proxy_resolver(Gio.SimpleProxyResolver.new(proxy, None))

    msg = Soup.Message.new("POST", endpoint)
    if msg is None:
        raise TranslationError(f"无效的 API URL：{endpoint}")

    headers = msg.get_request_headers()
    headers.append("Authorization", f"Bearer {api_key}")
    msg.set_request_body_from_bytes("application/json", GLib.Bytes.new(body))

    try:
        resp_gbytes = session.send_and_read(msg, None)
    except GLib.Error as exc:
        raise TranslationError(f"网络请求失败（请检查代理或网络）：{exc.message}") from exc

    status = int(msg.get_status())
    resp_bytes = resp_gbytes.get_data() if resp_gbytes is not None else b""
    return status, bytes(resp_bytes or b"")


def translate_image(
    image_path: str | Path,
    config: AppConfig,
    *,
    timeout: float = 45.0,
) -> str:
    api_key = config.effective_api_key()
    if not api_key:
        raise TranslationError(
            "未配置 API Key。请点击「⚙ 设置」填写 API Key，或设置环境变量 "
            "WAYVR_TRANSLATOR_API_KEY / GEMINI_API_KEY / OPENAI_API_KEY。"
        )

    base_url = config.base_url.strip().rstrip("/")
    if not base_url:
        raise TranslationError("API Base URL 不能为空，请在「⚙ 设置」中检查。")

    endpoint = (
        base_url
        if base_url.endswith("/chat/completions")
        else f"{base_url}/chat/completions"
    )

    image_bytes, mime_type = prepare_image_bytes(
        image_path,
        compress=config.compress_image,
        max_dim=config.max_image_dim,
        jpeg_quality=config.jpeg_quality,
    )
    payload = build_chat_payload(image_bytes, mime_type, config)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    status, resp_bytes = _http_post_json(
        endpoint,
        body,
        api_key,
        proxy_url=config.proxy_url,
        timeout=timeout,
    )

    if status < 200 or status >= 300:
        detail = resp_bytes.decode("utf-8", errors="replace").strip()
        if status in (401, 403):
            raise TranslationError(
                f"API 认证失败 (HTTP {status})，请检查 API Key 或权限。\n{detail[:300]}"
            )
        if status == 429:
            raise TranslationError(
                f"API 请求频率超限或配额不足 (HTTP 429)。\n{detail[:300]}"
            )
        raise TranslationError(f"API 请求失败 (HTTP {status})。\n{detail[:400]}")

    try:
        data = json.loads(resp_bytes.decode("utf-8"))
        choices = data.get("choices") or []
        message = choices[0]["message"]
        content = message.get("content", "")
        if isinstance(content, list):
            parts = [
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            content = "\n".join(p for p in parts if p)
        text = str(content).strip()
        if not text:
            raise TranslationError("模型返回了空内容。")
        return text
    except TranslationError:
        raise
    except Exception as exc:
        raise TranslationError(f"解析 API 返回结果失败：{exc}") from exc
