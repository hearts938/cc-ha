# cc-ha — отказоустойчивая инфраструктура контакт-центра

Учебная практика, профиль 09.03.01 (ЦКСС), вариант 34:
ОКВЭД 82.20 «Деятельность центров обработки телефонных вызовов».

## Состав

| Каталог | Содержание |
|---|---|
| `app/events.py` | правила проверки событий вызовов |
| `app/cc_api.py` | сервис регистрации событий (CTI-API): `/events`, `/healthz`, `/metrics` |
| `app/cc_report.py` | обработка журнала: уровень сервиса, потери, отказы узлов, Эрланг C |
| `app/generate_calls.py` | генератор учебного журнала (режимы `asis` и `tobe`) |
| `tests/` | автоматические тесты pytest |
| `sql/` | схема учебной БД, условные данные, загрузка, запросы |
| `tools/` | выгрузка журнала в CSV, проверка балансировки |
| `deploy/` | Dockerfile, docker-compose, nginx, Prometheus, Ansible |

## Запуск

```bash
python3 -m pytest -v
python3 -m app.generate_calls --mode asis --outage "pbx-02@10:20-10:35" --seed 7 > data/asis_outage.jsonl
python3 -m app.generate_calls --mode tobe --outage "pbx-02@10:20-10:35" --seed 7 > data/tobe_outage.jsonl
python3 -m app.cc_report data/asis_outage.jsonl     # код 2: нарушение уровня сервиса
python3 -m app.cc_report data/tobe_outage.jsonl     # код 0: норма

CC_PORT=8081 CC_NODE=api-01 CC_JOURNAL=data/api-01.jsonl python3 -m app.cc_api
docker compose -f deploy/docker-compose.yml up -d --build
tools/lb_check.sh data/tobe_normal.jsonl 40
ansible-playbook -i deploy/ansible/inventory-local.ini deploy/ansible/site.yml --check
```

Все данные условные; номера телефонов в журнал не попадают.
