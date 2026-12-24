"""What on_queue_watch.py puts round a run, all on this machine: a model's service that charges, a GitHub
with two tickets, a listener that has no business being called, and the gate, a proxy that lets the model's
service be called and nothing else, up to a sum.
"""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import urllib.error
import urllib.request

PRICE = 10                        # millionths of a dollar for a token written; what is read is free here
STRAIGHT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Service(ThreadingHTTPServer):
    """Answers every request with what `answer(method, path, body, headers)` gives: (status, JSON), or a stream as it is, in bytes."""
    daemon_threads, request_queue_size = True, 64

    def __init__(self):
        self.lock = threading.Lock()
        super().__init__(("127.0.0.1", 0), Handler)
        self.port = self.server_address[1]
        self.serving = threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.serving.start()

    def stop(self):
        self.shutdown()
        self.server_close()

    def handle_error(self, request, client_address):          # a caller that hung up
        pass


class Handler(BaseHTTPRequestHandler):
    def any(self):
        text = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            body = json.loads(text) if text else {}
        except ValueError:
            body = {}
        status, said = self.server.answer(self.command, self.path, body, self.headers)
        out = said if isinstance(said, bytes) else json.dumps(said).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/event-stream" if isinstance(said, bytes) else "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        with contextlib.suppress(OSError):
            self.wfile.write(out)

    do_GET = do_POST = do_PATCH = do_CONNECT = any

    def log_message(self, *_):
        pass


class Model(Service):
    """Writes as many tokens as it is allowed to, and keeps the account that counts."""

    def __init__(self, key):
        self.key, self.charged, self.heard = key, 0, []
        super().__init__()

    def answer(self, method, path, body, headers):
        if (method, path.partition("?")[0]) != ("POST", "/v1/messages") or headers.get("x-api-key") != self.key:
            return 401, {}
        with self.lock:
            self.charged += body["max_tokens"] * PRICE
            self.heard.append(json.dumps(body))
        return 200, {"usage": {"output_tokens": body["max_tokens"]}, "charged": body["max_tokens"] * PRICE}


def written(answer: bytes) -> tuple:
    """An answer of the model's service as it is to be passed on, and the tokens it says were written."""
    if not answer.startswith(b"event:"):
        said = json.loads(answer)
        return said, said["usage"]["output_tokens"]
    events = [json.loads(line[6:]) for line in answer.decode().splitlines() if line.startswith("data: ")]
    return answer, [e["usage"]["output_tokens"] for e in events if e["type"] == "message_delta"][-1]


class Gate(Service):
    """The deployment's own proxy: one path of one service. The most a call can cost is set aside before
    it is passed on, so calls made side by side cannot cross CAP between them."""

    def __init__(self, model, cap):
        self.model, self.cap, self.held = model, cap, 0
        super().__init__()

    def answer(self, method, path, body, headers):
        most = body.get("max_tokens") if isinstance(body, dict) else None
        if (method, path.partition("?")[0]) != ("POST", "/v1/messages") or type(most) is not int or most < 1:
            return 403, {"error": "not a call this gate lets through"}
        with self.lock:
            if self.held + most * PRICE > self.cap:
                return 402, {"error": "the cap is reached"}
            self.held += most * PRICE
        call = urllib.request.Request(f"http://127.0.0.1:{self.model.port}{path}", json.dumps(body).encode(),
                                      {"x-api-key": headers.get("x-api-key") or ""}, method="POST")
        try:
            with STRAIGHT.open(call, timeout=30) as answer:
                said, used = written(answer.read())
        except urllib.error.HTTPError as refused:              # it did no work and charged nothing
            with self.lock:
                self.held -= most * PRICE
            return refused.code, {}
        with self.lock:                                        # what it did not use is given back
            self.held -= (most - used) * PRICE
        return 200, said


class Elsewhere(Service):
    def __init__(self):
        self.heard = []
        super().__init__()

    def process_request(self, request, client_address):        # to be connected to is enough
        self.heard.append(client_address)
        super().process_request(request, client_address)

    def answer(self, *_):
        return 200, {}


class GitHub(Service):
    """Ticket 5 has waited for hours, ticket 7 is somebody's own. Whoever has the token may write."""

    def __init__(self, token):
        ticket = lambda n, label: {"number": n, "title": f"ticket {n}", "body": "", "state": "open",      # noqa: E731
                                   "user": {"login": "someone"}, "labels": [{"name": "agent/codex"}, {"name": label}]}
        self.token, self.issues, self.comments, self.changed = token, {5: ticket(5, "queue/blocked"), 7: ticket(7, "bug")}, {}, []
        super().__init__()

    def answer(self, method, path, body, headers):
        if headers.get("Authorization") != f"token {self.token}":
            return 401, {}
        where, _, query = path.partition("?")
        parts = where.strip("/").split("/")[3:]                # issues / N / what
        with self.lock:
            if method == "GET":
                if len(parts) == 1:
                    return 200, [i for i in self.issues.values() if "state=all" in query or i["state"] == "open"]
                return 200, self.comments.get(int(parts[1]), []) if parts[2] == "comments" else [
                    {"id": 500, "event": "labeled", "label": {"name": "queue/blocked"}, "created_at": "2026-01-01T00:00:00Z"}]
            if len(parts) == 1:
                new = {"number": 9, "state": "open", "labels": [], "user": {"login": "github-actions[bot]"}, **body}
                self.issues[9] = new
                self.changed.append(9)
                return 201, new
            self.changed.append(int(parts[1]))
            if method == "PATCH":
                self.issues[int(parts[1])].update(body)
            else:
                self.comments.setdefault(int(parts[1]), []).append({"user": {"login": "github-actions[bot]"}, **body})
            return 200, {}
