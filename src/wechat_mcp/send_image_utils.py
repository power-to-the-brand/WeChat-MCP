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
