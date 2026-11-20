"""Выгрузка журнала вызовов в CSV для загрузки в PostgreSQL (\\copy)."""

import csv
import sys

from app.events import EventError, parse_line

FIELDS = ("ts", "call_id", "event", "node", "queue", "agent",
          "wait_s", "talk_s")


def main(path: str) -> None:
    out = csv.writer(sys.stdout)
    out.writerow(FIELDS)
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                ev = parse_line(line)
            except EventError:
                continue
            ev["ts"] = ev["ts"].isoformat()
            out.writerow([ev.get(f) if ev.get(f) is not None else ""
                          for f in FIELDS])


if __name__ == "__main__":
    main(sys.argv[1])
