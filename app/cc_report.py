"""Обработка журнала вызовов контакт-центра и контроль уровня сервиса.

Запуск: python3 -m app.cc_report data/calls.jsonl [--json]
Код завершения: 0 - норма, 2 - нарушение уровня сервиса,
3 - недостаточно данных.
"""

import argparse
import json
import math
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from typing import Iterable

from app.events import EventError, parse_line

SL_THRESHOLD_S = 20  # ответ в течение 20 с
SL_TARGET = 0.80  # норматив 80/20
SHORT_ABANDON_S = 5  # короткие сбросы не учитываются
MAX_FAILED_SHARE = 0.01  # не более 1 % вызовов, не принятых узлами
GAP_S = 180  # пауза в поступлении вызовов на узел, считающаяся отказом
MIN_CALLS = 50


def erlang_c(load: float, agents: int) -> float:
    """Вероятность ожидания по формуле Эрланга C."""
    if agents <= load:
        return 1.0
    term, total = 1.0, 1.0
    for k in range(1, agents):
        term *= load / k
        total += term
    term *= load / agents
    top = term * agents / (agents - load)
    return top / (total + top)


def service_level(load: float, agents: int, aht: float, t: float) -> float:
    """Доля вызовов, принятых за время t, при заданной нагрузке."""
    if agents <= load:
        return 0.0
    pw = erlang_c(load, agents)
    return 1.0 - pw * math.exp(-(agents - load) * t / aht)


def required_agents(load: float, aht: float, t: float, target: float) -> int:
    """Наименьшее число операторов, обеспечивающее норматив."""
    agents = max(1, math.ceil(load))
    while service_level(load, agents, aht, t) < target:
        agents += 1
    return agents


def analyze(lines: Iterable[str], gap_s: int = GAP_S) -> dict:
    accepted, rejected = 0, Counter()
    by_event, by_node = Counter(), Counter()
    node_times = defaultdict(list)
    queues = defaultdict(Counter)
    waits, talks = [], []
    starts, intervals = {}, []
    seen, dropped = set(), 0
    arrivals = []
    first = last = None
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        try:
            ev = parse_line(line)
        except EventError as err:
            rejected[err.reason] += 1
            continue
        accepted += 1
        ts, kind, node, queue = ev["ts"], ev["event"], ev["node"], ev["queue"]
        first = ts if first is None or ts < first else first
        last = ts if last is None or ts > last else last
        by_event[kind] += 1
        if kind in ("offered", "failed"):
            arrivals.append(ts)
        if kind == "offered":
            node_times[node].append(ts)
        q = queues[queue]
        q[kind] += 1
        if kind == "failed" and ev["call_id"] in seen:
            dropped += 1  # разговор оборван при отказе узла
            starts.pop(ev["call_id"], None)
            by_node[(node, "failed")] += 1
            continue
        seen.add(ev["call_id"])
        if kind in ("offered", "failed"):
            by_node[(node, kind)] += 1
        if kind == "answered":
            waits.append(ev["wait_s"])
            if ev["wait_s"] <= SL_THRESHOLD_S:
                q["in_sl"] += 1
            starts[ev["call_id"]] = ts
        elif kind == "abandoned" and ev["wait_s"] < SHORT_ABANDON_S:
            q["short_abandoned"] += 1
        elif kind == "ended":
            talks.append(ev["talk_s"])
            if ev["call_id"] in starts:
                intervals.append((starts.pop(ev["call_id"]), ts))

    offered = by_event["offered"]
    failed = by_event["failed"] - dropped
    short = sum(q["short_abandoned"] for q in queues.values())
    in_sl = sum(q["in_sl"] for q in queues.values())
    duration = (last - first).total_seconds() if accepted else 0.0
    report = {
        "accepted": accepted,
        "rejected": dict(rejected),
        "period": [first.isoformat() if first else None,
                   last.isoformat() if last else None],
        "duration_s": duration,
        "events": dict(by_event),
        "calls_total": offered + failed,
        "offered": offered,
        "answered": by_event["answered"],
        "abandoned": by_event["abandoned"] - short,
        "failed": failed,
        "dropped": dropped,
    }
    base = offered - short
    report["service_level"] = in_sl / base if base else None
    report["abandon_rate"] = report["abandoned"] / offered if offered else None
    total = offered + failed
    report["failed_share"] = failed / total if total else None
    report["dropped_share"] = dropped / total if total else None
    report["asa_s"] = sum(waits) / len(waits) if waits else None
    report["aht_s"] = sum(talks) / len(talks) if talks else None

    report["queues"] = {}
    for name, q in sorted(queues.items()):
        qb = q["offered"] - q["short_abandoned"]
        report["queues"][name] = {
            "offered": q["offered"], "answered": q["answered"],
            "failed": q["failed"],
            "service_level": q["in_sl"] / qb if qb else None,
        }
    nodes = sorted(node_times)
    report["nodes"] = {
        n: {"offered": by_node[(n, "offered")],
            "failed": by_node[(n, "failed")]} for n in nodes}
    shares = [by_node[(n, "offered")] for n in nodes]
    report["imbalance"] = (max(shares) / min(shares)
                           if shares and min(shares) else None)
    report["outages"] = _outages(node_times, gap_s)
    report["peak_concurrent"] = _peak(intervals)

    span = ((max(arrivals) - min(arrivals)).total_seconds()
            if len(arrivals) > 1 else 0.0)
    if report["aht_s"] and span > 0:
        rate_h = total / span * 3600
        report["calls_per_hour"] = rate_h
        load = rate_h * report["aht_s"] / 3600
        report["load_erl"] = load
        report["agents_required"] = required_agents(
            load, report["aht_s"], SL_THRESHOLD_S, SL_TARGET)
    report["verdict"] = verdict(report)
    return report


def _outages(node_times: dict, gap_s: int) -> list:
    """Интервалы, когда узел молчал дольше gap_s, а другие работали."""
    result = []
    for node, times in node_times.items():
        times.sort()
        others = sorted(t for n, ts in node_times.items() if n != node
                        for t in ts)
        for a, b in zip(times, times[1:]):
            gap = (b - a).total_seconds()
            i = bisect_right(others, a)
            busy = i < len(others) and others[i] < b
            if gap > gap_s and busy:
                result.append({"node": node, "from": a.isoformat(),
                               "to": b.isoformat(), "seconds": gap})
    return sorted(result, key=lambda r: r["from"])


def _peak(intervals: list) -> int:
    points = [(s, 1) for s, _ in intervals] + [(e, -1) for _, e in intervals]
    current = peak = 0
    for _, delta in sorted(points, key=lambda p: (p[0], p[1])):
        current += delta
        peak = max(peak, current)
    return peak


def verdict(report: dict) -> str:
    if report["offered"] < MIN_CALLS:
        return "INSUFFICIENT_DATA"
    sl = report["service_level"] or 0.0
    if sl < SL_TARGET or (report["failed_share"] or 0.0) > MAX_FAILED_SHARE:
        return "SLA_VIOLATION"
    return "OK"


def _pct(value) -> str:
    return "-" if value is None else f"{100 * value:.1f}"


def format_report(r: dict) -> str:
    out = ["ОТЧЁТ ПО ЖУРНАЛУ ВЫЗОВОВ КОНТАКТ-ЦЕНТРА",
           f"Принято событий:        {r['accepted']}",
           f"Отклонено строк:        {sum(r['rejected'].values())}",
           f"Интервал:               {r['period'][0]} .. {r['period'][1]}",
           f"Вызовов всего:          {r['calls_total']}",
           f"  поступило в очередь:  {r['offered']}",
           f"  принято операторами:  {r['answered']}",
           f"  сброшено клиентами:   {r['abandoned']}",
           f"  не принято узлом:     {r['failed']}",
           f"  оборвано при отказе:  {r['dropped']}",
           f"Уровень сервиса 20 с, %: {_pct(r['service_level'])}",
           f"Доля сбросов, %:        {_pct(r['abandon_rate'])}",
           f"Не принято узлами, %:   {_pct(r['failed_share'])}",
           f"Оборвано при отказе, %: {_pct(r['dropped_share'])}",
           f"Среднее ожидание, с:    {r['asa_s'] or 0:.1f}",
           f"Средний разговор, с:    {r['aht_s'] or 0:.1f}",
           f"Пик одновременных разговоров: {r['peak_concurrent']}"]
    if "load_erl" in r:
        out.append(f"Интенсивность, выз./ч:  {r['calls_per_hour']:.0f}")
        out.append(f"Нагрузка, Эрл:          {r['load_erl']:.2f}")
        out.append(f"Требуется операторов (80/20): {r['agents_required']}")
    out.append("По узлам (поступило / потеряно):")
    for node, v in r["nodes"].items():
        out.append(f"  {node:<8} {v['offered']:>6} {v['failed']:>6}")
    if r["imbalance"]:
        out.append(f"Отношение нагрузки узлов: {r['imbalance']:.2f}")
    out.append("Перерывы в работе узлов:")
    for o in r["outages"] or [{"node": "нет", "from": "", "to": "",
                               "seconds": 0}]:
        out.append(f"  {o['node']} {o['from'][11:19]}-{o['to'][11:19]}"
                   f" {o['seconds']:.0f} с" if o["from"] else "  нет")
    out.append(f"Вывод: {r['verdict']}")
    return "\n".join(out)


EXIT_CODES = {"OK": 0, "SLA_VIOLATION": 2, "INSUFFICIENT_DATA": 3}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--gap", type=int, default=GAP_S)
    args = parser.parse_args(argv)
    with open(args.journal, encoding="utf-8") as fh:
        report = analyze(fh, args.gap)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_report(report))
    return EXIT_CODES[report["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
