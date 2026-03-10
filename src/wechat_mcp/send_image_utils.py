from __future__ import annotations

import time

import AppKit
import httpx
from ApplicationServices import (
    AXUIElementPerformAction,
    kAXRaiseAction,
)
from Quartz import kCGEventFlagMaskCommand

from .logging_config import logger
from .reply_to_messages_by_chat_utils import find_input_field, press_return
from .wechat_accessibility import get_wechat_ax_app, send_key_with_modifiers

_SUPPORTED_FORMATS: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
}


def download_image(url: str, timeout: float = 30.0) -> tuple[bytes, str]:
    """Download an image from a URL. Returns (raw_bytes, extension).

    Raises ValueError if the content-type is not a supported image format.
    Raises on HTTP errors.
    """
    logger.info("Downloading image from %s", url)
    response = httpx.get(url, timeout=timeout, follow_redirects=True)
    response.raise_for_status()

    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    ext = _SUPPORTED_FORMATS.get(content_type)
    if ext is None:
        raise ValueError(
            f"Unsupported image format: {content_type!r}. "
            f"Supported: {', '.join(sorted(_SUPPORTED_FORMATS.keys()))}"
        )

    logger.info("Downloaded %d bytes, detected format=%s", len(response.content), ext)
    return response.content, ext


def send_image_to_chat(image_bytes: bytes) -> None:
    """Paste an image into the currently open WeChat chat and send it.

    1. Load image_bytes into NSImage
    2. Save current clipboard, copy NSImage to clipboard
    3. Focus chat input, Cmd+V to paste, Return to send
    4. Restore previous clipboard contents
    """
    # Load image into NSImage
    ns_data = AppKit.NSData.dataWithBytes_length_(image_bytes, len(image_bytes))
    ns_image = AppKit.NSImage.alloc().initWithData_(ns_data)
    if ns_image is None:
        raise ValueError("Failed to create NSImage from downloaded bytes")

    pb = AppKit.NSPasteboard.generalPasteboard()

    # Save existing clipboard contents
    old_items = pb.pasteboardItems()
    old_change_count = pb.changeCount()

    # Copy image to clipboard
    pb.clearContents()
    pb.writeObjects_([ns_image])

    try:
        # Focus input field and paste
        ax_app = get_wechat_ax_app()
        input_field = find_input_field(ax_app)
        AXUIElementPerformAction(input_field, kAXRaiseAction)
        time.sleep(0.1)

        # Cmd+V to paste image
        keycode_v = 9
        send_key_with_modifiers(keycode_v, kCGEventFlagMaskCommand)
        time.sleep(0.3)

        # Press Return to send
        press_return()
        logger.info("Image sent to chat via clipboard paste")
    finally:
        # Restore clipboard (best effort)
        if old_items and pb.changeCount() != old_change_count:
            pb.clearContents()
            # Re-write old items' data back
            for item in old_items:
                new_item = AppKit.NSPasteboardItem.alloc().init()
                for ptype in item.types():
                    data = item.dataForType_(ptype)
                    if data:
                        new_item.setData_forType_(data, ptype)
                pb.writeObjects_([new_item])
