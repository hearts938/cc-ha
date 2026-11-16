"""Тесты обработки журнала вызовов и расчёта показателей."""

import json

import pytest

from app import cc_report
from app.cc_report import analyze, erlang_c, required_agents, service_level
from app.events import EventError, parse_line
from app.generate_calls import generate, parse_outage

T0 = "2026-11-16T10:00:"


def ev(sec, call, kind, node="pbx-01", queue="general", **extra):
    data = {"ts": f"{T0}{sec:02d}+03:00", "call_id": call, "event": kind,
            "node": node, "queue": queue}
    data.update(extra)
    return json.dumps(data)


def answered_call(sec, call, wait, talk, node="pbx-01"):
    return [ev(sec, call, "offered", node),
            ev(sec, call, "answered", node, agent="op-01", wait_s=wait),
            ev(sec + 1, call, "ended", node, agent="op-01", talk_s=talk)]


def test_valid_event_is_parsed():
    e = parse_line(ev(1, "c-1", "answered", agent="op-01", wait_s=3))
    assert e["event"] == "answered" and e["wait_s"] == 3.0


@pytest.mark.parametrize("line,reason", [
    ("{bad", "bad_json"),
    ('{"ts":"2026-11-16T10:00:00Z"}', "missing_call_id"),
    (ev(1, "c-1", "teleport"), "unknown_event"),
    (ev(1, "c-1", "offered", queue="vip"), "unknown_queue"),
    (ev(1, "c-1", "answered", wait_s=3), "missing_agent"),
    (ev(1, "c-1", "answered", agent="op-01", wait_s=-1), "bad_wait_s"),
    (ev(1, "c-1", "offered", phone="+79990000000"), "personal_data"),
], ids=["json", "no_call_id", "event", "queue", "agent", "wait", "phone"])
def test_invalid_events_are_rejected(line, reason):
    with pytest.raises(EventError) as err:
        parse_line(line)
    assert err.value.reason == reason


def test_counts_and_rejections():
    lines = answered_call(1, "c-1", 5, 100) + ["", "{bad",
                                                ev(2, "c-2", "teleport")]
    r = analyze(lines)
    assert r["accepted"] == 3
    assert r["rejected"] == {"bad_json": 1, "unknown_event": 1}
    assert r["answered"] == 1 and r["aht_s"] == 100.0


def test_service_level_excludes_short_abandons():
    lines = (answered_call(1, "c-1", 10, 60) + answered_call(2, "c-2", 40, 60)
             + [ev(3, "c-3", "offered"),
                ev(5, "c-3", "abandoned", wait_s=2)])
    r = analyze(lines)
    # 1 ответ в пределах 20 с из 2 учитываемых вызовов
    assert r["service_level"] == pytest.approx(0.5)
    assert r["abandoned"] == 0


def test_failed_and_dropped_calls():
    lines = (answered_call(1, "c-1", 1, 60, "pbx-02")
             + [ev(3, "c-2", "failed", "pbx-02"),
                ev(4, "c-3", "offered", "pbx-02"),
                ev(5, "c-3", "failed", "pbx-02")])
    r = analyze(lines)
    assert r["failed"] == 1 and r["dropped"] == 1
    assert r["calls_total"] == 3
    assert r["failed_share"] == pytest.approx(1 / 3)


def test_outage_detected_when_other_node_works():
    lines = [ev(0, "c-1", "offered", "pbx-02")]
    lines += [ev(s, f"c-{s}", "offered", "pbx-01") for s in range(1, 60, 5)]
    lines.append(json.dumps({"ts": "2026-11-16T10:05:00+03:00",
                             "call_id": "c-x", "event": "offered",
                             "node": "pbx-02", "queue": "general"}))
    r = analyze(lines, gap_s=120)
    assert [o["node"] for o in r["outages"]] == ["pbx-02"]
    assert r["outages"][0]["seconds"] == 300


def test_peak_concurrent_calls():
    lines = (answered_call(1, "c-1", 0, 10) + answered_call(1, "c-2", 0, 10)
             + answered_call(5, "c-3", 0, 10))
    assert analyze(lines)["peak_concurrent"] == 2


def test_erlang_c_known_value():
    # Классический пример: 2 Эрл, 3 оператора -> P(ожид.) = 0,444
    assert erlang_c(2.0, 3) == pytest.approx(0.4444, abs=1e-4)


def test_service_level_grows_with_agents():
    low = service_level(18, 19, 180, 20)
    high = service_level(18, 22, 180, 20)
    assert 0 < low < high < 1


def test_required_agents_meets_target():
    n = required_agents(18, 180, 20, 0.8)
    assert service_level(18, n, 180, 20) >= 0.8
    assert service_level(18, n - 1, 180, 20) < 0.8


def test_verdict_insufficient_data():
    assert analyze(answered_call(1, "c-1", 1, 60))["verdict"] == \
        "INSUFFICIENT_DATA"


def test_generated_asis_loses_calls_on_outage():
    out = parse_outage("pbx-02@10:20-10:35")
    lines = [json.dumps(e) for e in generate(mode="asis", outage=out,
                                             seed=7)]
    r = analyze(lines)
    assert r["failed"] > 0 and r["verdict"] == "SLA_VIOLATION"


def test_generated_tobe_keeps_accepting_calls():
    out = parse_outage("pbx-02@10:20-10:35")
    lines = [json.dumps(e) for e in generate(mode="tobe", outage=out,
                                             seed=7)]
    r = analyze(lines)
    assert r["failed"] == 0 and r["verdict"] == "OK"
    assert r["outages"][0]["node"] == "pbx-02"


def test_cli_exit_code(tmp_path, capsys):
    path = tmp_path / "calls.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in generate(seed=3)))
    assert cc_report.main([str(path)]) == 0
    assert "Вывод: OK" in capsys.readouterr().out
