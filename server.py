"""
Claude Sessions Explorer - Local server
HTTP (18924) for static files + API
WebSocket (18925) for embedded terminal via websockets + winpty
"""

import http.server
import json
import os
import subprocess
import threading
import shutil
import asyncio
import base64
import tempfile
import time
from socketserver import ThreadingMixIn

FAVORITES_FILE = os.path.expanduser("~/.claude/favorites.json")
NAMES_FILE = os.path.expanduser("~/.claude/session-names.json")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HTTP_PORT = 18924
WS_PORT = 18925

CLAUDE_PATH = shutil.which("claude") or shutil.which("claude.cmd") or "claude"
UPLOAD_DIR = os.path.join(tempfile.gettempdir(), "claude-sessions-uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

try:
    from winpty import PtyProcess
    HAS_PTY = True
except ImportError:
    HAS_PTY = False


def save_favorites(favs):
    with open(FAVORITES_FILE, "w", encoding="utf-8") as f:
        json.dump(list(dict.fromkeys(favs)), f, ensure_ascii=False, indent=2)


# ── WebSocket terminal (asyncio + websockets + winpty) ─────────────

async def ws_terminal_handler(websocket):
    import websockets
    params = dict(p.split("=", 1) for p in (websocket.request.path.split("?", 1)[1] if "?" in websocket.request.path else "").split("&") if "=" in p)
    session_id = params.get("session", "")
    project = params.get("project", r"C:\ProjetsNeoteem")
    perm_mode = params.get("permMode", "")

    from urllib.parse import unquote
    project = unquote(project)
    perm_mode = unquote(perm_mode)

    cwd = project.replace("/", "\\")
    if not os.path.isdir(cwd):
        cwd = r"C:\ProjetsNeoteem"

    parts = ["claude"]
    if session_id:
        parts += ["--resume", session_id]
    if perm_mode:
        parts += ["--permission-mode", perm_mode]
    claude_cmd = " ".join(parts)

    print(f"[WS] cmd={claude_cmd} cwd={cwd}", flush=True)

    # Wait for initial resize
    dims = (24, 80)
    try:
        first_msg = await asyncio.wait_for(websocket.recv(), timeout=5)
        info = json.loads(first_msg)
        if "cols" in info and "rows" in info:
            dims = (info["rows"], info["cols"])
    except Exception:
        pass

    if not HAS_PTY:
        await websocket.send("\x1b[31mpywinpty manquant\x1b[0m\r\n")
        await websocket.close()
        return

    try:
        pty = PtyProcess.spawn(f"cmd /c {claude_cmd}", cwd=cwd, dimensions=dims)
    except Exception as e:
        await websocket.send(f"\x1b[31mPTY error: {e}\x1b[0m\r\n")
        await websocket.close()
        return

    print(f"[WS] PTY started {dims[1]}x{dims[0]}", flush=True)

    loop = asyncio.get_event_loop()
    closed = asyncio.Event()

    # Reader: PTY stdout → WebSocket
    async def pty_reader():
        while not closed.is_set():
            try:
                data = await loop.run_in_executor(None, lambda: pty.read(4096) if pty.isalive() else None)
                if data is None:
                    break
                await websocket.send(data)
            except Exception:
                break
        await safe_send("\r\n\x1b[90m--- Session terminee ---\x1b[0m\r\n")

    async def safe_send(msg):
        try:
            await websocket.send(msg)
        except Exception:
            pass

    # Writer: WebSocket → PTY stdin
    async def ws_reader():
        try:
            async for message in websocket:
                if isinstance(message, str):
                    # Check for resize
                    if message.startswith("{") and "cols" in message:
                        try:
                            info = json.loads(message)
                            if "cols" in info and "rows" in info:
                                pty.setwinsize(info["rows"], info["cols"])
                                continue
                        except Exception:
                            pass
                    pty.write(message)
        except Exception:
            pass

    reader_task = asyncio.create_task(pty_reader())
    writer_task = asyncio.create_task(ws_reader())

    done, pending = await asyncio.wait(
        [reader_task, writer_task],
        return_when=asyncio.FIRST_COMPLETED,
    )

    closed.set()
    for task in pending:
        task.cancel()

    try:
        pty.close()
    except Exception:
        pass

    print("[WS] Done", flush=True)


def start_ws_server():
    import websockets

    async def run():
        async with websockets.serve(
            ws_terminal_handler,
            "127.0.0.1",
            WS_PORT,
            origins=None,  # Allow all origins
        ):
            print(f"WS:     ws://localhost:{WS_PORT}", flush=True)
            await asyncio.Future()  # Run forever

    asyncio.run(run())


# ── HTTP handler ───────────────────────────────────────────────────

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def do_GET(self):
        if self.path == "/api/refresh":
            try:
                import subprocess as sp
                sp.run(["python", os.path.join(BASE_DIR, "extract-sessions.py")], cwd=BASE_DIR, timeout=30)
                self._json_response({"ok": True})
            except Exception as e:
                self._json_response({"error": str(e)})
            return

        if self.path.startswith("/usage-data.json"):
            usage_file = os.path.join(BASE_DIR, "usage-data.json")
            stale = not os.path.exists(usage_file) or (time.time() - os.path.getmtime(usage_file)) > 300
            if stale:
                try:
                    subprocess.run(
                        ["python", os.path.join(BASE_DIR, "fetch-usage.py"), "fast"],
                        cwd=BASE_DIR, timeout=30
                    )
                except Exception:
                    pass
            if os.path.exists(usage_file):
                with open(usage_file, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(body)
            else:
                self._json_response({"quotas": [], "dailyActivity": []})
            return

        if self.path == "/api/favorites":
            favs = []
            if os.path.exists(FAVORITES_FILE):
                with open(FAVORITES_FILE, "r", encoding="utf-8") as f:
                    favs = json.load(f)
            self._json_response(favs)
            return

        if self.path == "/api/session-names":
            names = {}
            if os.path.exists(NAMES_FILE):
                with open(NAMES_FILE, "r", encoding="utf-8") as f:
                    names = json.load(f)
            self._json_response(names)
            return

        return super().do_GET()

    def do_POST(self):
        if self.path == "/api/favorites/sync":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length))
            if isinstance(body, list):
                save_favorites(body)
            self._json_response({"ok": True})
            return

        if self.path == "/api/upload-image":
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length))
                data_url = body.get("data", "")
                # Parse data:image/png;base64,...
                header, b64 = data_url.split(",", 1)
                ext = "png"
                if "jpeg" in header or "jpg" in header:
                    ext = "jpg"
                elif "gif" in header:
                    ext = "gif"
                elif "webp" in header:
                    ext = "webp"
                filename = f"img_{int(time.time()*1000)}.{ext}"
                filepath = os.path.join(UPLOAD_DIR, filename)
                with open(filepath, "wb") as f:
                    f.write(base64.b64decode(b64))
                self._json_response({"path": filepath.replace("\\", "/")})
            except Exception as e:
                self._json_response({"error": str(e)})
            return

        if self.path == "/api/download-image":
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length))
                url = body.get("url", "")
                import urllib.request
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                resp = urllib.request.urlopen(req, timeout=10)
                data = resp.read()
                ct = resp.headers.get("Content-Type", "image/png")
                ext = "png"
                if "jpeg" in ct or "jpg" in ct: ext = "jpg"
                elif "gif" in ct: ext = "gif"
                elif "webp" in ct: ext = "webp"
                elif "svg" in ct: ext = "svg"
                filename = f"img_{int(time.time()*1000)}.{ext}"
                filepath = os.path.join(UPLOAD_DIR, filename)
                with open(filepath, "wb") as f:
                    f.write(data)
                data_url = f"data:{ct};base64,{base64.b64encode(data).decode()}"
                self._json_response({"path": filepath.replace("\\", "/"), "dataUrl": data_url})
            except Exception as e:
                self._json_response({"error": str(e)})
            return

        if self.path == "/api/rename-session":
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length))
                sid = body.get("sessionId", "")
                name = body.get("name", "").strip()
                if sid:
                    names = {}
                    if os.path.exists(NAMES_FILE):
                        with open(NAMES_FILE, "r", encoding="utf-8") as f:
                            names = json.load(f)
                    if name:
                        names[sid] = name
                    else:
                        names.pop(sid, None)
                    with open(NAMES_FILE, "w", encoding="utf-8") as f:
                        json.dump(names, f, ensure_ascii=False, indent=2)
                self._json_response({"ok": True})
            except Exception as e:
                self._json_response({"error": str(e)})
            return

        if self.path == "/api/open-session":
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length))
                session_id = body.get("sessionId", "")
                if session_id:
                    project = body.get("project", "C:\\ProjetsNeoteem").replace("/", "\\")
                    dangerously = body.get("dangerously", False)
                    flags = " --dangerously-skip-permissions" if dangerously else ""
                    bat = os.path.join(BASE_DIR, "_resume.bat")
                    with open(bat, "wb") as f:
                        f.write(f"@echo off\r\nset CLAUDECODE=\r\ncd /d \"{project}\"\r\ncmd /k claude --resume {session_id}{flags}\r\n".encode())
                    os.startfile(bat)
                    self._json_response({"ok": True})
                else:
                    self.send_response(400)
                    self.end_headers()
            except Exception as e:
                self._json_response({"error": str(e)})
            return

        self.send_response(404)
        self.end_headers()

    def _json_response(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def log_message(self, format, *args):
        pass


class ThreadingHTTPServer(ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main():
    print(f"Claude: {CLAUDE_PATH}", flush=True)
    print(f"PTY:    {'winpty' if HAS_PTY else 'ABSENT'}", flush=True)

    # Start WebSocket server in background thread
    ws_thread = threading.Thread(target=start_ws_server, daemon=True)
    ws_thread.start()

    # Start HTTP server (main thread)
    server = ThreadingHTTPServer(("127.0.0.1", HTTP_PORT), Handler)
    print(f"HTTP:   http://localhost:{HTTP_PORT}", flush=True)
    print("Ready.\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
        server.server_close()


if __name__ == "__main__":
    main()
