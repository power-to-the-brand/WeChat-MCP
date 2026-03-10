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
