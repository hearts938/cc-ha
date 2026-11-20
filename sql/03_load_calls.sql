-- Загрузка журнала вызовов в базу данных.
-- Подготовка: python3 -m tools.journal_to_csv data/tobe_outage.jsonl > data/calls.csv
-- Запуск: psql -d contact_center -f sql/03_load_calls.sql
\copy call_stage FROM 'data/calls.csv' WITH (FORMAT csv, HEADER true)

-- Один вызов - одна строка: исход определяется по набору его событий.
WITH agg AS (
    SELECT call_id, MIN(queue) AS queue, MIN(node) AS node,
           MAX(agent) AS agent, MIN(ts) AS offered_at,
           MAX(wait_s) AS wait_s, MAX(talk_s) AS talk_s,
           CASE
               WHEN bool_or(event = 'failed') AND bool_or(event = 'offered')
                   THEN 'оборван'
               WHEN bool_or(event = 'failed') THEN 'не принят'
               WHEN bool_or(event = 'abandoned') THEN 'сброшен'
               ELSE 'принят'
           END AS result
    FROM call_stage
    GROUP BY call_id
)
INSERT INTO call (call_code, client_id, queue_id, node_id, operator_id,
                  offered_at, wait_s, talk_s, result)
SELECT a.call_id, 1 + abs(hashtext(a.call_id)) % 300,
       q.queue_id, n.node_id, o.operator_id,
       a.offered_at, a.wait_s, a.talk_s, a.result
FROM agg AS a
JOIN queue AS q ON q.code = a.queue
JOIN node AS n ON n.name = a.node
LEFT JOIN operator AS o ON o.login = a.agent
ORDER BY a.offered_at;

INSERT INTO call_event (call_id, event_type, occurred_at)
SELECT c.call_id, s.event, s.ts
FROM call_stage AS s
JOIN call AS c ON c.call_code = s.call_id;

-- Обращения создаются по принятым вызовам; запись разговора хранится 3 года.
INSERT INTO ticket (client_id, topic_id, status, created_at, closed_at)
SELECT client_id, 1 + call_id % 5,
       CASE WHEN call_id % 7 = 0 THEN 'передано' ELSE 'решено' END,
       offered_at, offered_at + make_interval(secs => talk_s)
FROM call WHERE result = 'принят' ORDER BY call_id;

UPDATE call AS c SET ticket_id = t.ticket_id
FROM ticket AS t
WHERE t.client_id = c.client_id AND t.created_at = c.offered_at;

INSERT INTO recording (call_id, storage_path, keep_until)
SELECT call_id, 'rec/2026/11/16/' || call_code || '.opus', DATE '2029-11-16'
FROM call AS c
JOIN client AS cl USING (client_id)
WHERE result = 'принят' AND cl.rec_consent;

INSERT INTO quality_review (call_id, reviewer_id, score, politeness_ok)
SELECT call_id, 21, 70 + call_id % 31, call_id % 13 <> 0
FROM call WHERE result = 'принят' AND call_id % 10 = 0;

TRUNCATE call_stage;
