"""Правила проверки событий вызовов контакт-центра (CDR-события)."""

import json
from datetime import datetime, timezone

# Типы событий жизненного цикла вызова.
EVENT_TYPES = {
    "offered": "Вызов поступил в очередь",
    "answered": "Вызов принят оператором",
    "abandoned": "Клиент положил трубку, не дождавшись ответа",
    "ended": "Разговор завершён",
    "failed": "Вызов не обслужен из-за недоступности узла",
}
QUEUES = ("general", "billing", "tech")
REQUIRED_FIELDS = ("ts", "call_id", "event", "node", "queue")
MAX_EVENT_BYTES = 2048


class EventError(ValueError):
    """Причина, по которой событие не принято."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def parse_timestamp(value: object) -> datetime:
    """Разбирает метку времени ISO 8601 (без зоны считается UTC)."""
    if not isinstance(value, str):
        raise EventError("bad_timestamp")
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise EventError("bad_timestamp") from exc
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def _non_negative(data: dict, field: str) -> float:
    value = data.get(field)
    if not isinstance(value, (int, float)) or value < 0:
        raise EventError(f"bad_{field}")
    return float(value)


def validate_event(data: object) -> dict:
    """Проверяет разобранное событие и возвращает нормализованный вид."""
    if not isinstance(data, dict):
        raise EventError("not_an_object")
    for field in REQUIRED_FIELDS:
        if field not in data:
            raise EventError(f"missing_{field}")
    if data["event"] not in EVENT_TYPES:
        raise EventError("unknown_event")
    if data["queue"] not in QUEUES:
        raise EventError("unknown_queue")
    for field in ("call_id", "node"):
        if not isinstance(data[field], str) or not data[field].strip():
            raise EventError(f"bad_{field}")
    # Номер телефона в событие не передаётся: только его хеш.
    if "phone" in data or "ani" in data:
        raise EventError("personal_data")
    event = {
        "ts": parse_timestamp(data["ts"]),
        "call_id": data["call_id"],
        "event": data["event"],
        "node": data["node"],
        "queue": data["queue"],
        "agent": data.get("agent"),
    }
    if event["event"] in ("answered", "abandoned"):
        event["wait_s"] = _non_negative(data, "wait_s")
    if event["event"] == "ended":
        event["talk_s"] = _non_negative(data, "talk_s")
    if event["event"] in ("answered", "ended") and not event["agent"]:
        raise EventError("missing_agent")
    return event


def parse_line(line: str) -> dict:
    """Разбирает одну строку журнала JSON Lines."""
    if len(line.encode("utf-8")) > MAX_EVENT_BYTES:
        raise EventError("too_large")
    try:
        data = json.loads(line)
    except json.JSONDecodeError as exc:
        raise EventError("bad_json") from exc
    return validate_event(data)
