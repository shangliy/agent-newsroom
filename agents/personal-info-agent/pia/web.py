"""One local page: ask, see checked claims, edit the memory. Listens on 127.0.0.1 only."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .agent import ask
from .cli import log
from .memory import Memory

PAGE = Path(__file__).with_name("page.html")


def make_server(model, port, memory_path=None, record=log):
    lock = threading.Lock()
    mem = lambda: Memory(memory_path) if memory_path else Memory()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body, kind="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def local(self):  # refuse other sites and rebinding
            host, port_ = self.headers.get("Host", ""), self.server.server_port
            if host in (f"127.0.0.1:{port_}", f"localhost:{port_}"):
                return True
            self.reply(403, {"error": "local use only"})
            return False

        def do_GET(self):
            if not self.local():
                return
            if self.path == "/":
                self.reply(200, PAGE.read_bytes(), "text/html")
            elif self.path == "/memory":
                self.reply(200, {"preferences": mem().preferences})
            else:
                self.reply(404, {"error": "not found"})

        def do_POST(self):
            if not self.local():
                return
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.reply(415, {"error": "JSON only"})
            size = int(self.headers.get("Content-Length", 0))
            if size > 50_000:
                return self.reply(413, {"error": "too large"})
            try:
                body = json.loads(self.rfile.read(size))
                if self.path == "/ask":
                    with lock:
                        result = ask(body["question"], model, mem())
                        record(result)
                    self.reply(200, result)
                elif self.path == "/memory":
                    m = mem()
                    m.replace(body["preferences"])
                    self.reply(200, {"preferences": m.preferences})
                else:
                    self.reply(404, {"error": "not found"})
            except (KeyError, TypeError, ValueError) as e:
                self.reply(400, {"error": str(e)})
            except Exception as e:
                self.reply(502, {"error": str(e)})

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(model, port):
    try:
        server = make_server(model, port)
    except OSError as e:
        raise SystemExit(f"Cannot use port {port} ({e.strerror}). Choose another with --port.")
    print(f"Open http://127.0.0.1:{port}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
