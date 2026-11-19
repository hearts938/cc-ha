"""Тесты сервиса регистрации событий вызовов (CTI-API)."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from app.cc_api import build_server

GOOD = {"ts": "2026-11-16T10:00:01+03:00", "call_id": "c-1",
        "event": "offered", "node": "pbx-01", "queue": "general"}


@pytest.fixture
def api(tmp_path):
    journal = tmp_path / "journal.jsonl"
    drain = tmp_path / "drain"
    server, state = build_server(0, str(journal), "api-test", str(drain))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield base, journal, drain, state
    server.shutdown()


def request(url, data=None):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, method="POST" if body
                                 else "GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode()


def test_health_ok(api):
    base, *_ = api
    code, body = request(base + "/healthz")
    assert code == 200 and json.loads(body)["node"] == "api-test"


def test_health_drain_returns_503(api):
    base, _, drain, _ = api
    drain.write_text("")
    code, _ = request(base + "/healthz")
    assert code == 503


def test_events_refused_in_drain_mode(api):
    base, journal, drain, _ = api
    drain.write_text("")
    code, body = request(base + "/events", GOOD)
    assert code == 503 and json.loads(body)["error"] == "drain"
    assert not journal.exists()


def test_batch_partially_accepted(api):
    base, journal, _, state = api
    bad = dict(GOOD, event="teleport")
    code, body = request(base + "/events", [GOOD, bad, dict(GOOD,
                                                            call_id="c-2")])
    assert code == 202
    assert json.loads(body)["errors"] == {"unknown_event": 1}
    assert len(journal.read_text().splitlines()) == 2
    assert state.accepted == 2 and state.rejected == 1


def test_only_invalid_events_rejected(api):
    base, journal, _, _ = api
    code, _ = request(base + "/events", [dict(GOOD, phone="+7999")])
    assert code == 422 and not journal.exists()


def test_metrics_exposed(api):
    base, *_ = api
    request(base + "/events", GOOD)
    code, body = request(base + "/metrics")
    assert code == 200 and "cc_events_accepted_total 1" in body


def test_unknown_path(api):
    base, *_ = api
    assert request(base + "/nope")[0] == 404
