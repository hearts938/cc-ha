"""Сервис регистрации событий вызовов (CTI-API) контакт-центра.

Принимает события от узлов IP-АТС и дописывает их в журнал JSON Lines.
Параметры задаются переменными окружения:
CC_PORT (8080), CC_NODE (имя экземпляра), CC_JOURNAL (путь к журналу),
CC_DRAIN (файл-флаг вывода экземпляра из балансировки).
"""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.events import EventError, validate_event

MAX_BODY = 1_000_000
MAX_BATCH = 1000


class State:
    def __init__(self, journal: str, node: str, drain: str):
        self.journal, self.node, self.drain = journal, node, drain
        self.lock = threading.Lock()
        self.accepted = 0
        self.rejected = 0
        self.requests = 0

    def append(self, lines: list) -> None:
        with self.lock:
            with open(self.journal, "a", encoding="utf-8") as fh:
                fh.write("".join(lines))
            self.accepted += len(lines)


def make_handler(state: State):
    class Handler(BaseHTTPRequestHandler):
        server_version = "cc-api/1.0"

        def _send(self, code: int, body, ctype="application/json"):
            if not isinstance(body, str):
                body = json.dumps(body, ensure_ascii=False)
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Node", state.node)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt, *args):  # журнал доступа не нужен
            pass

        def do_GET(self):
            state.requests += 1
            if self.path == "/healthz":
                if os.path.exists(state.drain):
                    self._send(503, {"status": "drain", "node": state.node})
                else:
                    self._send(200, {"status": "ok", "node": state.node})
            elif self.path == "/metrics":
                self._send(200, (
                    "# TYPE cc_events_accepted_total counter\n"
                    f"cc_events_accepted_total {state.accepted}\n"
                    "# TYPE cc_events_rejected_total counter\n"
                    f"cc_events_rejected_total {state.rejected}\n"
                    "# TYPE cc_http_requests_total counter\n"
                    f"cc_http_requests_total {state.requests}\n"),
                    "text/plain")
            else:
                self._send(404, {"error": "not_found"})

        def do_POST(self):
            state.requests += 1
            if self.path != "/events":
                return self._send(404, {"error": "not_found"})
            if os.path.exists(state.drain):
                # Экземпляр выводится из работы: балансировщик повторит
                # запрос на другом экземпляре.
                return self._send(503, {"error": "drain",
                                        "node": state.node})
            size = int(self.headers.get("Content-Length") or 0)
            if size <= 0 or size > MAX_BODY:
                return self._send(413, {"error": "bad_size"})
            try:
                data = json.loads(self.rfile.read(size))
            except json.JSONDecodeError:
                return self._send(400, {"error": "bad_json"})
            items = data if isinstance(data, list) else [data]
            if len(items) > MAX_BATCH:
                return self._send(413, {"error": "batch_too_large"})
            lines, errors = [], {}
            for item in items:
                try:
                    validate_event(item)
                except EventError as err:
                    errors[err.reason] = errors.get(err.reason, 0) + 1
                    continue
                lines.append(json.dumps(item, ensure_ascii=False) + "\n")
            state.rejected += sum(errors.values())
            if lines:
                state.append(lines)
            code = 202 if lines else 422
            self._send(code, {"accepted": len(lines),
                              "rejected": sum(errors.values()),
                              "errors": errors, "node": state.node})

    return Handler


def build_server(port: int, journal: str, node: str, drain: str):
    state = State(journal, node, drain)
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(state))
    return server, state


def main() -> None:
    port = int(os.environ.get("CC_PORT", "8080"))
    node = os.environ.get("CC_NODE", "api-01")
    journal = os.environ.get("CC_JOURNAL", "data/journal.jsonl")
    drain = os.environ.get("CC_DRAIN", "/tmp/cc-api.drain")
    server, _ = build_server(port, journal, node, drain)
    print(f"cc-api {node} listening on :{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
