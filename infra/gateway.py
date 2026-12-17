"""One-run Chat Completions endpoint. No client-controlled upstream URLs."""

import json
import os
import ssl
import time
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

REQUEST_LIMIT = 5


def target(url):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
        or parsed.path.endswith("/chat/completions")
    ):
        raise ValueError(
            "Use an HTTPS API base URL without credentials, query or endpoint"
        )
    return parsed


def mock(body):
    """Exercise native tool calling. Echo the observation; never score this result."""
    last = body["messages"][-1]
    message = {"role": "assistant", "content": None}
    if last["role"] == "tool":
        message["content"] = last["content"]
    else:
        name = "get_first_brewed_brand"
        if name not in {tool["function"]["name"] for tool in body["tools"]}:
            raise ValueError("Missing exercise tool")
        message["tool_calls"] = [
            {
                "type": "function",
                "id": "offline-1",
                "function": {"name": name, "arguments": "{}"},
            }
        ]
    return {
        "id": "offline",
        "created": int(time.time()),
        "object": "chat.completion",
        "model": body.get("model", "offline-test"),
        "choices": [
            {
                "index": 0,
                "message": message,
                "finish_reason": "tool_calls" if "tool_calls" in message else "stop",
            }
        ],
    }


def forward(body):
    if (
        body.get("model") != os.environ["MODEL"]
        or body.get("stream")
        or body.get("n", 1) != 1
    ):
        raise ValueError("Unexpected request")
    dest = target(os.environ["BASE_URL"])
    payload = {
        k: body[k]
        for k in ("model", "messages", "temperature", "tools", "tool_choice")
        if k in body
    }
    payload["max_tokens"] = 2048
    conn = HTTPSConnection(
        dest.hostname, dest.port, timeout=60, context=ssl.create_default_context()
    )
    try:
        conn.request(
            "POST",
            dest.path.rstrip("/") + "/chat/completions",
            json.dumps(payload),
            {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            print("Provider HTTP", response.status)
            raise ValueError("Provider rejected request")
        data = response.read(4_194_304)
        if KEY.encode() in data:
            raise ValueError("Unexpected credential in response")
        return json.loads(data)
    finally:
        conn.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, status, data):
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self.send_json(200 if self.path == "/health" else 404, {})

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.send_json(404, {})
        if self.server.remaining <= 0:
            return self.send_json(403, {"error": "model request budget exhausted"})
        self.server.remaining -= 1
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 1_048_576:
                raise ValueError("Request size")
            body = json.loads(self.rfile.read(size))
            result = forward(body) if LIVE else mock(body)
        except Exception as exc:
            print("Gateway error:", type(exc).__name__)
            return self.send_json(
                400, {"error": "Request failed; inspect gateway status"}
            )
        self.send_json(200, result)


if __name__ == "__main__":
    LIVE = os.environ["MODE"] == "live"
    if LIVE:
        target(os.environ["BASE_URL"])
        KEY = Path("/run/secrets/provider_key").read_text().strip()
        if not KEY:
            raise SystemExit("Missing provider key")
    with HTTPServer(("0.0.0.0", 8080), Handler) as server:
        server.remaining = REQUEST_LIMIT
        server.serve_forever()
