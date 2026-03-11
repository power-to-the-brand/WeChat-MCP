"""Standalone HTTP API for WeChat message fetch, reply, and image sending.

Exposes four endpoints:
  POST /fetch_messages  – fetch recent messages from a chat
  POST /reply_message   – send a reply to a chat
  POST /send_image      – download an image from a URL and send it to a chat
  POST /send            – send texts and images in one call (texts first, then images)
"""

from __future__ import annotations

import argparse
import logging
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field
import uvicorn

from .logging_config import logger
from .fetch_messages_by_chat_utils import ChatMessage, fetch_recent_messages
from .reply_to_messages_by_chat_utils import send_message
from .send_image_utils import download_image, send_image_to_chat
from .wechat_accessibility import get_current_chat_name, open_chat_for_contact

app = FastAPI(title="WeChat API", version="0.1.0")


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class FetchRequest(BaseModel):
    chat_name: str
    last_n: int = Field(default=50, ge=1)


class ReplyRequest(BaseModel):
    chat_name: str
    reply_message: str


class SendImageRequest(BaseModel):
    chat_name: str
    image_url: str


class SendRequest(BaseModel):
    chat_name: str
    content: list[str] = Field(default_factory=list)
    image_urls: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ensure_chat_open(chat_name: str) -> dict[str, Any] | None:
    """Open the target chat if not already active. Returns error dict or None."""
    current_chat = get_current_chat_name()
    same_chat = current_chat == chat_name if current_chat is not None else False
    if not same_chat:
        open_result = open_chat_for_contact(chat_name)
        if isinstance(open_result, dict) and open_result.get("error"):
            return open_result
    return None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.post("/fetch_messages")
def fetch_messages(req: FetchRequest) -> list[dict[str, Any]]:
    """Fetch recent messages for a specific chat (contact or group)."""
    try:
        logger.info("fetch_messages called for chat=%s", req.chat_name)

        err = _ensure_chat_open(req.chat_name)
        if err is not None:
            enriched = dict(err)
            enriched.setdefault("tool", "fetch_messages")
            return [enriched]

        messages: list[ChatMessage] = fetch_recent_messages(last_n=req.last_n)
        result = [msg.to_dict() for msg in messages]
        logger.info("Returning %d messages for chat=%s", len(result), req.chat_name)
        return result
    except Exception as exc:
        logger.exception("Error in fetch_messages for chat=%s: %s", req.chat_name, exc)
        return [{"error": str(exc), "chat_name": req.chat_name}]


@app.post("/reply_message")
def reply_message(req: ReplyRequest) -> dict[str, Any]:
    """Send a reply to a chat (contact or group)."""
    try:
        logger.info("reply_message called for chat=%s", req.chat_name)

        err = _ensure_chat_open(req.chat_name)
        if err is not None:
            return {
                "error": err.get("error"),
                "chat_name": req.chat_name,
                "candidates": err.get("candidates", {}),
                "sent": False,
            }

        send_message(req.reply_message)
        logger.info(
            "Reply sent to chat=%s; message length=%d",
            req.chat_name,
            len(req.reply_message),
        )
        return {
            "chat_name": req.chat_name,
            "reply_message": req.reply_message,
            "sent": True,
        }
    except Exception as exc:
        logger.exception("Error in reply_message for chat=%s: %s", req.chat_name, exc)
        return {"error": str(exc), "chat_name": req.chat_name}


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


@app.post("/send")
def send(req: SendRequest) -> dict[str, Any]:
    """Send text messages and images to a chat. Texts are sent first, then images."""
    try:
        logger.info(
            "send called for chat=%s, texts=%d, images=%d",
            req.chat_name, len(req.content), len(req.image_urls),
        )

        err = _ensure_chat_open(req.chat_name)
        if err is not None:
            return {
                "error": err.get("error"),
                "chat_name": req.chat_name,
                "candidates": err.get("candidates", {}),
                "sent_texts": 0,
                "sent_images": 0,
            }

        # Send text messages first
        for text in req.content:
            if text.strip():
                send_message(text)
                logger.info("Text sent to chat=%s; length=%d", req.chat_name, len(text))

        # Then send images
        sent_images = []
        for url in req.image_urls:
            image_bytes, ext = download_image(url)
            send_image_to_chat(image_bytes)
            sent_images.append({"image_url": url, "format": ext, "size_bytes": len(image_bytes)})
            logger.info("Image sent to chat=%s; url=%s", req.chat_name, url)

        return {
            "chat_name": req.chat_name,
            "sent_texts": len([t for t in req.content if t.strip()]),
            "sent_images": len(sent_images),
            "images": sent_images,
        }
    except Exception as exc:
        logger.exception("Error in send for chat=%s: %s", req.chat_name, exc)
        return {"error": str(exc), "chat_name": req.chat_name}


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="WeChat HTTP API Server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    if args.debug:
        logger.setLevel(logging.DEBUG)

    logger.info("Starting WeChat API Server on %s:%d", args.host, args.port)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
