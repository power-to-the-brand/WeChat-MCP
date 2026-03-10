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
