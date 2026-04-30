# What Tek Changed

This document tracks the changes made by Tek to the WeChat MCP project.

## Why This Change?

The original project exposes WeChat control **only through the MCP protocol**, which requires an MCP client (like Claude Code, Claude Desktop, or Codex) to invoke tools. This works well for LLM-driven workflows, but it creates a hard dependency on the MCP ecosystem.

**The goal:** Leverage the existing macOS Accessibility API integration and expose the same WeChat control through a **standard REST API**. This makes the automation accessible to any HTTP client — curl, Python scripts, webhooks, browser extensions, or other services — without needing an MCP client in the loop.

Think of it as **decoupling the WeChat automation engine from the MCP transport**. The same accessibility primitives (find chat, focus input, set text, press Return, clipboard paste) now power both:

- The MCP server for LLM-native workflows
- A standalone FastAPI server for everything else

---

## Changes

### 1. Image Sending via URL

Added the ability to send images to WeChat chats by downloading them from a URL.

**How it works:**

1. **Download** – Fetches the image from the provided URL (supports JPEG, PNG, GIF)
2. **Clipboard** – Loads the image into macOS clipboard via `NSImage`
3. **Paste** – Focuses the chat input field and simulates **Cmd+V**
4. **Send** – Presses **Return** to send the image
5. **Restore** – Restores the previous clipboard contents (best effort)

**Files added:**

- `src/wechat_mcp/send_image_utils.py` – Image download and clipboard paste logic

### 2. Standalone HTTP API Server

Added a FastAPI-based HTTP server for direct integration without MCP.

**Available endpoints:**

| Endpoint               | Description                            |
| ---------------------- | -------------------------------------- |
| `POST /fetch_messages` | Fetch recent messages from a chat      |
| `POST /reply_message`  | Send a text reply to a chat            |
| `POST /send_image`     | Download an image from URL and send it |
| `POST /send`           | Send both text and images in one call  |

**File added:**

- `src/wechat_mcp/api_server.py` – FastAPI server with endpoints

---

## How to Start the Servers

> **Note:** The `wechat-mcp` console script was replaced with `wechat-api` in `pyproject.toml`. Use `python -m` module commands for the MCP server.

### Standalone HTTP API Server

```bash
# Using the console script
uv run wechat-api --port 8000

# Or via module
uv run python -m wechat_mcp.api_server --port 8000
```

With debug logging:

```bash
uv run wechat-api --port 8000 --debug
```

### Enable MCP Protocol Debugging

```bash
uv run python -m wechat_mcp.mcp_server --mcp-debug --transport stdio
```

---

## Requirements

- macOS (uses Accessibility API)
- WeChat for Mac installed and running
- Python 3.12+
- Accessibility permissions for terminal

**Grant Accessibility permissions:**

1. Open **System Settings → Privacy & Security → Accessibility**
2. Add your terminal application (Terminal.app, iTerm2, etc.)
3. Ensure WeChat is running before using the server
