"""Генератор учебного журнала вызовов контакт-центра.

Моделирует очередь M/M/c с уходом нетерпеливых клиентов и два узла IP-АТС.
Режим asis: вызовы закреплены за узлом статически (по номеру линии),
при отказе узла вызовы теряются. Режим tobe: балансировщик направляет
вызов на наименее загруженный исправный узел.
"""

import argparse
import heapq
import json
import math
import random
from datetime import datetime, timedelta

START = datetime.fromisoformat("2026-11-16T10:00:00+03:00")
NODES = ("pbx-01", "pbx-02")
QUEUE_WEIGHTS = (("general", 0.5), ("billing", 0.3), ("tech", 0.2))


def parse_outage(text):
    """'pbx-02@10:20-10:35' -> ('pbx-02', начало, конец)."""
    if not text:
        return None
    node, span = text.split("@")
    a, b = span.split("-")
    day = START.date().isoformat()
    tz = START.isoformat()[19:]
    return (node, datetime.fromisoformat(f"{day}T{a}:00{tz}"),
            datetime.fromisoformat(f"{day}T{b}:00{tz}"))


def generate(calls_per_hour=360, hours=1.0, agents=20, aht=180.0,
             patience=90.0, mode="tobe", outage=None, seed=1):
    rnd = random.Random(seed)
    sigma = 0.6
    mu = math.log(aht) - sigma ** 2 / 2
    free = [(START, f"op-{i:02d}") for i in range(1, agents + 1)]
    heapq.heapify(free)
    active = []  # (окончание обслуживания, узел)
    events, t, n = [], START, 0
    end = START + timedelta(hours=hours)
    rr = 0
    while True:
        t += timedelta(seconds=rnd.expovariate(calls_per_hour / 3600))
        if t >= end:
            break
        n += 1
        call_id = f"c-{n:06d}"
        queue = rnd.choices([q for q, _ in QUEUE_WEIGHTS],
                            [w for _, w in QUEUE_WEIGHTS])[0]
        down = set()
        if outage and outage[1] <= t < outage[2]:
            down.add(outage[0])
        while active and active[0][0] <= t:
            heapq.heappop(active)
        if mode == "asis":
            node = NODES[rnd.random() < 0.5]
            if node in down:
                events.append(_ev(t, call_id, "failed", node, queue))
                continue
        else:
            alive = [x for x in NODES if x not in down]
            load = {x: sum(1 for _, nd in active if nd == x) for x in alive}
            best = min(load.values())
            cands = [x for x in alive if load[x] == best]
            node = cands[rr % len(cands)]
            rr += 1
        events.append(_ev(t, call_id, "offered", node, queue))
        wait_limit = rnd.expovariate(1 / patience)
        free_at, agent = free[0]
        start = max(t, free_at)
        wait = (start - t).total_seconds()
        if wait > wait_limit:
            gone = t + timedelta(seconds=wait_limit)
            events.append(_ev(gone, call_id, "abandoned", node, queue,
                              wait_s=round(wait_limit, 1)))
            heapq.heappush(active, (gone, node))
            continue
        heapq.heappop(free)
        talk = rnd.lognormvariate(mu, sigma)
        finish = start + timedelta(seconds=talk)
        heapq.heappush(free, (finish, agent))
        heapq.heappush(active, (finish, node))
        events.append(_ev(start, call_id, "answered", node, queue,
                          agent=agent, wait_s=round(wait, 1)))
        events.append(_ev(finish, call_id, "ended", node, queue,
                          agent=agent, talk_s=round(talk, 1)))
    events = _cut_by_outage(events, outage)
    events.sort(key=lambda e: e["ts"])
    return events


def _cut_by_outage(events, outage):
    """Вызовы, обслуживаемые отказавшим узлом, обрываются."""
    if not outage:
        return events
    node, a, b = outage
    a_s = a.isoformat(timespec="seconds")
    b_s = b.isoformat(timespec="seconds")
    cut, result = set(), []
    for ev in sorted(events, key=lambda e: e["ts"]):
        if ev["call_id"] in cut:
            continue
        if (ev["node"] == node and a_s <= ev["ts"] < b_s
                and ev["event"] != "failed"):
            cut.add(ev["call_id"])
            result.append(_ev(a, ev["call_id"], "failed", node,
                              ev["queue"]))
            continue
        result.append(ev)
    return result


def _ev(ts, call_id, kind, node, queue, **extra):
    ev = {"ts": ts.isoformat(timespec="seconds"), "call_id": call_id,
          "event": kind, "node": node, "queue": queue}
    ev.update(extra)
    return ev


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--calls-per-hour", type=float, default=360)
    p.add_argument("--hours", type=float, default=1.0)
    p.add_argument("--agents", type=int, default=20)
    p.add_argument("--aht", type=float, default=180)
    p.add_argument("--patience", type=float, default=90)
    p.add_argument("--mode", choices=("asis", "tobe"), default="tobe")
    p.add_argument("--outage", help="узел@ЧЧ:ММ-ЧЧ:ММ")
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args(argv)
    for ev in generate(a.calls_per_hour, a.hours, a.agents, a.aht,
                       a.patience, a.mode, parse_outage(a.outage), a.seed):
        print(json.dumps(ev, ensure_ascii=False))


if __name__ == "__main__":
    main()
