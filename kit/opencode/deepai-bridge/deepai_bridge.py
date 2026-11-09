"""Bridge from DeepAI Code's loopback model transport to an OpenAI-compatible endpoint.

DeepAI Code (the desktop app) starts a private OpenAI-shaped server on a random
127.0.0.1 port with a random bearer capability, and writes both into
~/.deepai-code/userdata/deepai/pi/deepai/models.json. This bridge re-reads that
file when it changes, so it survives app restarts, and re-exposes it on a stable
port with no auth. Stdlib only.

Notes:
  * Upstream rejects requests that carry no system/developer message
    ("This request is not one DeepAI Code sends."), so one is injected if absent.
  * The app must be running. /health reports whether the file is readable.

Run:    pythonw deepai_bridge.py     (listens on 127.0.0.1:8799)
Health: http://127.0.0.1:8799/health
"""
import http.client
import json
import os
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("DEEPAI_BRIDGE_PORT", "8799"))
MODELS_JSON = os.environ.get("DEEPAI_MODELS_JSON") or os.path.join(
    os.path.expanduser("~"), ".deepai-code", "userdata", "deepai", "pi", "deepai", "models.json"
)
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deepai_bridge.log")
HOP_HEADERS = {"host", "content-length", "connection", "accept-encoding",
               "transfer-encoding", "keep-alive", "origin", "referer"}
INJECTED_SYSTEM = "You are a coding agent."

_lock = threading.Lock()
_cache = {"mtime": None, "base_url": None, "api_key": None, "models": []}
_stats = {"requests": 0, "errors": 0, "upstream_reloads": 0, "started": time.time()}


def log(msg):
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")


def load_upstream():
    """Return (base_url, api_key, models), reloading when models.json changes."""
    try:
        mtime = os.stat(MODELS_JSON).st_mtime
    except OSError:
        raise RuntimeError(
            f"models.json not found: {MODELS_JSON} - is DeepAI Code installed and signed in?"
        )
    with _lock:
        if _cache["mtime"] == mtime:
            return _cache["base_url"], _cache["api_key"], _cache["models"]
        with open(MODELS_JSON, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        provider = (data.get("providers") or {}).get("deepai") or {}
        base_url, api_key = provider.get("baseUrl"), provider.get("apiKey")
        if not base_url or not api_key:
            raise RuntimeError("models.json has no deepai provider (not signed in?)")
        _cache.update(mtime=mtime, base_url=base_url.rstrip("/"), api_key=api_key,
                      models=provider.get("models") or [])
        _stats["upstream_reloads"] += 1
        log(f"upstream {base_url}, {len(_cache['models'])} models")
        return _cache["base_url"], _cache["api_key"], _cache["models"]


def upstream_request(base_url, api_key, path, body, extra_headers):
    parsed = urllib.parse.urlsplit(base_url)
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=900)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        **extra_headers,
    }
    conn.request("POST", path, body=body, headers=headers)
    return conn, conn.getresponse()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply_json(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/health", "/"):
            try:
                base_url, _, models = load_upstream()
                healthy = True
                info = {"upstream": base_url, "models": len(models)}
            except Exception as exc:                      # noqa: BLE001 - report, never crash
                healthy, info = False, {"error": str(exc)}
            self.reply_json(200 if healthy else 503,
                            {**_stats, "healthy": healthy, "port": PORT, **info})
            return
        if path in ("/v1/models", "/models"):
            try:
                _, _, models = load_upstream()
            except Exception as exc:                      # noqa: BLE001
                self.reply_json(503, {"error": {"message": str(exc), "type": "bridge_error"}})
                return
            self.reply_json(200, {"object": "list", "data": [
                {"id": m["id"], "object": "model", "owned_by": "deepai",
                 "name": m.get("name", m["id"]),
                 "context_window": m.get("contextWindow"),
                 "max_tokens": m.get("maxTokens")}
                for m in models
            ]})
            return
        self.reply_json(404, {"error": {"message": "not found", "type": "bridge_error"}})

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        if path not in ("/v1/chat/completions", "/chat/completions"):
            self.reply_json(404, {"error": {"message": "not found", "type": "bridge_error"}})
            return

        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            payload = json.loads(body or b"{}")
            base_url, api_key, _ = load_upstream()
        except Exception as exc:                          # noqa: BLE001
            _stats["errors"] += 1
            self.reply_json(503, {"error": {"message": str(exc), "type": "bridge_error"}})
            return

        # Upstream only accepts requests shaped like the app's own: it needs a
        # system/developer turn present. OpenCode's harness sends one anyway.
        messages = payload.get("messages") or []
        if isinstance(messages, list) and not any(
            isinstance(m, dict) and m.get("role") in ("system", "developer") for m in messages
        ):
            payload["messages"] = [{"role": "system", "content": INJECTED_SYSTEM}] + messages

        if isinstance(payload.get("model"), str):
            payload["model"] = payload["model"].replace("deepai/", "", 1)

        # Upstream streams when the field is absent; OpenAI means non-streaming.
        payload.setdefault("stream", False)

        extra = {}
        affinity = self.headers.get("X-Session-Affinity")
        if affinity:
            extra["X-Session-Affinity"] = affinity

        conn = None
        try:
            conn, resp = upstream_request(
                base_url, api_key, "/chat/completions", json.dumps(payload), extra)
            _stats["requests"] += 1
            if resp.status != 200:
                data = resp.read()
                _stats["errors"] += 1
                log(f"upstream {resp.status} model={payload.get('model')} {data[:200]!r}")
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.getheader("Content-Type") or "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            self.send_response(200)
            self.send_header("Content-Type", resp.getheader("Content-Type") or "application/json")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            try:
                while chunk := resp.read1(8192):
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
            except (BrokenPipeError, ConnectionResetError):
                log("client disconnected mid-stream")
        except (ConnectionError, OSError, http.client.HTTPException) as exc:
            _stats["errors"] += 1
            log(f"upstream unreachable: {exc}")
            self.reply_json(502, {"error": {
                "message": f"DeepAI Code transport unreachable ({exc}). Is the app running?",
                "type": "bridge_error"}})
        finally:
            if conn is not None:
                conn.close()


if __name__ == "__main__":
    log(f"listening on 127.0.0.1:{PORT}, reading {MODELS_JSON}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
