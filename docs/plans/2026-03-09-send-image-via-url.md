# Send Image via URL Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a `POST /send_image` endpoint that downloads an image from a remote URL and sends it into a WeChat chat via clipboard paste.

**Architecture:** Download image from HTTP URL using `httpx`, load into `NSImage`, copy to macOS `NSPasteboard`, focus the chat input field, simulate Cmd+V paste, then press Return to send. Clipboard contents are saved before and restored after.

**Tech Stack:** httpx (HTTP download), AppKit/NSImage + NSPasteboard (clipboard), Quartz (key simulation), FastAPI (endpoint)

---

### Task 1: Image Download Utility

**Files:**
- Create: `src/wechat_mcp/send_image_utils.py`
- Test: `tests/test_send_image.py`

**Step 1: Write the failing test**

```python
# tests/test_send_image.py
from __future__ import annotations

import pytest
from unittest.mock import patch, MagicMock
from wechat_mcp.send_image_utils import download_image


class TestDownloadImage:
    def test_download_jpeg(self):
        """download_image returns bytes and detected extension for JPEG."""
        fake_response = MagicMock()
        fake_response.status_code = 200
        fake_response.content = b"\xff\xd8\xff\xe0" + b"\x00" * 100  # JPEG magic bytes
        fake_response.headers = {"content-type": "image/jpeg"}
        fake_response.raise_for_status = MagicMock()

        with patch("wechat_mcp.send_image_utils.httpx.get", return_value=fake_response):
            data, ext = download_image("https://example.com/photo.jpg")

        assert isinstance(data, bytes)
        assert len(data) > 0
        assert ext == ".jpg"

    def test_download_png(self):
        """download_image returns .png extension for PNG content-type."""
        fake_response = MagicMock()
        fake_response.status_code = 200
        fake_response.content = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
        fake_response.headers = {"content-type": "image/png"}
        fake_response.raise_for_status = MagicMock()

        with patch("wechat_mcp.send_image_utils.httpx.get", return_value=fake_response):
            data, ext = download_image("https://example.com/photo.png")

        assert ext == ".png"

    def test_download_gif(self):
        """download_image returns .gif extension for GIF content-type."""
        fake_response = MagicMock()
        fake_response.status_code = 200
        fake_response.content = b"GIF89a" + b"\x00" * 100
        fake_response.headers = {"content-type": "image/gif"}
        fake_response.raise_for_status = MagicMock()

        with patch("wechat_mcp.send_image_utils.httpx.get", return_value=fake_response):
            data, ext = download_image("https://example.com/anim.gif")

        assert ext == ".gif"

    def test_download_unsupported_format_raises(self):
        """download_image raises ValueError for unsupported content-type."""
        fake_response = MagicMock()
        fake_response.status_code = 200
        fake_response.content = b"\x00" * 100
        fake_response.headers = {"content-type": "image/webp"}
        fake_response.raise_for_status = MagicMock()

        with patch("wechat_mcp.send_image_utils.httpx.get", return_value=fake_response):
            with pytest.raises(ValueError, match="Unsupported image format"):
                download_image("https://example.com/photo.webp")

    def test_download_http_error_raises(self):
        """download_image propagates HTTP errors."""
        fake_response = MagicMock()
        fake_response.raise_for_status.side_effect = Exception("404 Not Found")

        with patch("wechat_mcp.send_image_utils.httpx.get", return_value=fake_response):
            with pytest.raises(Exception, match="404 Not Found"):
                download_image("https://example.com/missing.jpg")
```

**Step 2: Run test to verify it fails**

Run: `cd /Users/tekloon/pttb/WeChat-MCP && python -m pytest tests/test_send_image.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'wechat_mcp.send_image_utils'`

**Step 3: Write minimal implementation**

```python
# src/wechat_mcp/send_image_utils.py
from __future__ import annotations

import httpx

from .logging_config import logger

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
```

**Step 4: Run test to verify it passes**

Run: `cd /Users/tekloon/pttb/WeChat-MCP && python -m pytest tests/test_send_image.py::TestDownloadImage -v`
Expected: All 5 tests PASS

**Step 5: Commit**

```bash
git add src/wechat_mcp/send_image_utils.py tests/test_send_image.py
git commit -m "feat: add image download utility with format validation"
```

---

### Task 2: Clipboard Image Paste Function

**Files:**
- Modify: `src/wechat_mcp/send_image_utils.py`

**Step 1: Write the failing test**

Append to `tests/test_send_image.py`:

```python
from wechat_mcp.send_image_utils import send_image_to_chat


class TestSendImageToChat:
    @patch("wechat_mcp.send_image_utils.press_return")
    @patch("wechat_mcp.send_image_utils.send_key_with_modifiers")
    @patch("wechat_mcp.send_image_utils.find_input_field")
    @patch("wechat_mcp.send_image_utils.get_wechat_ax_app")
    @patch("wechat_mcp.send_image_utils.AppKit")
    def test_send_image_calls_paste_and_return(
        self, mock_appkit, mock_get_app, mock_find_input, mock_send_key, mock_press_return
    ):
        """send_image_to_chat copies image to clipboard, pastes, and presses return."""
        # Minimal valid 1x1 PNG
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
            b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00"
            b"\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00"
            b"\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        mock_ax_app = MagicMock()
        mock_get_app.return_value = mock_ax_app
        mock_input = MagicMock()
        mock_find_input.return_value = mock_input

        mock_pb = MagicMock()
        mock_appkit.NSPasteboard.generalPasteboard.return_value = mock_pb
        mock_ns_image = MagicMock()
        mock_appkit.NSImage.alloc.return_value.initWithData_.return_value = mock_ns_image

        send_image_to_chat(png_bytes)

        # Clipboard was cleared and image was set
        mock_pb.clearContents.assert_called_once()
        # Paste (Cmd+V) was invoked
        mock_send_key.assert_called()
        # Return was pressed
        mock_press_return.assert_called_once()
```

**Step 2: Run test to verify it fails**

Run: `cd /Users/tekloon/pttb/WeChat-MCP && python -m pytest tests/test_send_image.py::TestSendImageToChat -v`
Expected: FAIL with `ImportError: cannot import name 'send_image_to_chat'`

**Step 3: Write minimal implementation**

Append to `src/wechat_mcp/send_image_utils.py`:

```python
import time

import AppKit
from ApplicationServices import (
    AXUIElementPerformAction,
    kAXRaiseAction,
)
from Quartz import kCGEventFlagMaskCommand

from .wechat_accessibility import get_wechat_ax_app, send_key_with_modifiers
from .reply_to_messages_by_chat_utils import find_input_field, press_return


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
```

**Step 4: Run test to verify it passes**

Run: `cd /Users/tekloon/pttb/WeChat-MCP && python -m pytest tests/test_send_image.py::TestSendImageToChat -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/wechat_mcp/send_image_utils.py tests/test_send_image.py
git commit -m "feat: add clipboard-based image paste and send function"
```

---

### Task 3: FastAPI Endpoint

**Files:**
- Modify: `src/wechat_mcp/api_server.py`
- Modify: `pyproject.toml` (add `httpx` dependency)

**Step 1: Add `httpx` to dependencies**

In `pyproject.toml`, add `"httpx>=0.27.0"` to the `dependencies` list.

**Step 2: Write the failing test**

Append to `tests/test_send_image.py`:

```python
from fastapi.testclient import TestClient
from wechat_mcp.api_server import app

client = TestClient(app)


class TestSendImageEndpoint:
    @patch("wechat_mcp.api_server.send_image_to_chat")
    @patch("wechat_mcp.api_server.download_image")
    @patch("wechat_mcp.api_server._ensure_chat_open", return_value=None)
    def test_send_image_success(self, mock_open, mock_download, mock_send):
        """POST /send_image with valid URL returns sent=True."""
        mock_download.return_value = (b"fake-image-bytes", ".jpg")

        resp = client.post("/send_image", json={
            "chat_name": "TestChat",
            "image_url": "https://example.com/photo.jpg",
        })

        assert resp.status_code == 200
        body = resp.json()
        assert body["sent"] is True
        assert body["chat_name"] == "TestChat"
        mock_download.assert_called_once_with("https://example.com/photo.jpg")
        mock_send.assert_called_once_with(b"fake-image-bytes")

    @patch("wechat_mcp.api_server._ensure_chat_open")
    def test_send_image_chat_not_found(self, mock_open):
        """POST /send_image returns error when chat is not found."""
        mock_open.return_value = {"error": "Chat not found", "candidates": {}}

        resp = client.post("/send_image", json={
            "chat_name": "NoSuchChat",
            "image_url": "https://example.com/photo.jpg",
        })

        assert resp.status_code == 200
        body = resp.json()
        assert body["sent"] is False
        assert "error" in body

    @patch("wechat_mcp.api_server.download_image")
    @patch("wechat_mcp.api_server._ensure_chat_open", return_value=None)
    def test_send_image_bad_format(self, mock_open, mock_download):
        """POST /send_image returns error for unsupported format."""
        mock_download.side_effect = ValueError("Unsupported image format: 'image/webp'")

        resp = client.post("/send_image", json={
            "chat_name": "TestChat",
            "image_url": "https://example.com/photo.webp",
        })

        assert resp.status_code == 200
        body = resp.json()
        assert body["sent"] is False
        assert "Unsupported" in body["error"]
```

**Step 3: Run test to verify it fails**

Run: `cd /Users/tekloon/pttb/WeChat-MCP && python -m pytest tests/test_send_image.py::TestSendImageEndpoint -v`
Expected: FAIL (endpoint doesn't exist yet)

**Step 4: Write the endpoint**

Add to `src/wechat_mcp/api_server.py`:

1. Add imports at top:
```python
from .send_image_utils import download_image, send_image_to_chat
```

2. Add request model after existing models:
```python
class SendImageRequest(BaseModel):
    chat_name: str
    image_url: str
```

3. Add endpoint after existing endpoints:
```python
@app.post("/send_image")
def send_image(req: SendImageRequest) -> dict[str, Any]:
    """Download an image from a URL and send it to a chat."""
    try:
        logger.info("send_image called for chat=%s, url=%s", req.chat_name, req.image_url)

        err = _ensure_chat_open(req.chat_name)
        if err is not None:
            return {
                "error": err.get("error"),
                "chat_name": req.chat_name,
                "candidates": err.get("candidates", {}),
                "sent": False,
            }

        image_bytes, ext = download_image(req.image_url)
        send_image_to_chat(image_bytes)

        logger.info("Image sent to chat=%s (format=%s, size=%d bytes)", req.chat_name, ext, len(image_bytes))
        return {
            "chat_name": req.chat_name,
            "image_url": req.image_url,
            "format": ext,
            "size_bytes": len(image_bytes),
            "sent": True,
        }
    except Exception as exc:
        logger.exception("Error in send_image for chat=%s: %s", req.chat_name, exc)
        return {"error": str(exc), "chat_name": req.chat_name, "sent": False}
```

**Step 5: Run test to verify it passes**

Run: `cd /Users/tekloon/pttb/WeChat-MCP && python -m pytest tests/test_send_image.py::TestSendImageEndpoint -v`
Expected: All 3 tests PASS

**Step 6: Run all tests**

Run: `cd /Users/tekloon/pttb/WeChat-MCP && python -m pytest tests/test_send_image.py -v`
Expected: All 9 tests PASS

**Step 7: Commit**

```bash
git add src/wechat_mcp/api_server.py src/wechat_mcp/send_image_utils.py tests/test_send_image.py pyproject.toml
git commit -m "feat: add POST /send_image endpoint for sending images via URL"
```

---

### Task 4: Manual Integration Test

**Files:** None (manual verification)

**Step 1: Install updated dependencies**

Run: `cd /Users/tekloon/pttb/WeChat-MCP && uv pip install -e ".[dev]"` or `uv pip install -e .`

**Step 2: Start the API server**

Run: `wechat-api --debug`

**Step 3: Test with a real image URL**

```bash
curl -X POST http://127.0.0.1:8000/send_image \
  -H "Content-Type: application/json" \
  -d '{"chat_name": "File Transfer", "image_url": "https://www.google.com/images/branding/googlelogo/2x/googlelogo_color_272x92dp.png"}'
```

Use "File Transfer" (WeChat's self-chat) to test safely.

**Step 4: Verify**

- Image appears in the File Transfer chat
- Response includes `"sent": true`, `"format": ".png"`, and `"size_bytes"` > 0

**Step 5: Commit (if any fixes were needed)**

```bash
git add -u
git commit -m "fix: adjustments from manual integration testing"
```
