-- Запросы к учебной базе данных.
-- Запуск: psql -d contact_center -f sql/04_queries.sql

-- Q1. Показатели обслуживания по очередям: уровень сервиса 80/20.
SELECT q.name AS queue,
       COUNT(*) AS calls,
       COUNT(*) FILTER (WHERE c.result = 'принят') AS answered,
       ROUND(100.0 * COUNT(*) FILTER (
                 WHERE c.result IN ('принят', 'оборван')
                   AND c.wait_s <= q.sl_seconds)
             / COUNT(*) FILTER (
                 WHERE c.result <> 'не принят'
                   AND NOT (c.result = 'сброшен' AND c.wait_s < 5)), 1)
           AS sl_percent,
       ROUND(AVG(c.talk_s), 0) AS aht_s
FROM call AS c
JOIN queue AS q ON q.queue_id = c.queue_id
GROUP BY q.queue_id, q.name
ORDER BY q.queue_id;

-- Q2. Распределение вызовов по узлам IP-АТС и потери.
SELECT n.name AS node,
       COUNT(*) AS calls,
       COUNT(*) FILTER (WHERE c.result IN ('не принят', 'оборван')) AS lost,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS share_percent
FROM call AS c
JOIN node AS n ON n.node_id = c.node_id
GROUP BY n.name
ORDER BY n.name;

-- Q3. Вызовы в интервале инцидента узла: кто их обслужил.
SELECT n.name AS node, i.started_at::time AS from_t,
       i.ended_at::time AS to_t,
       COUNT(*) FILTER (WHERE c.offered_at >= i.started_at
                          AND c.offered_at < i.ended_at) AS in_window,
       COUNT(*) FILTER (WHERE c.offered_at >= i.started_at
                          AND c.offered_at < i.ended_at
                          AND c.node_id <> i.node_id) AS other_node,
       COUNT(*) FILTER (WHERE c.node_id = i.node_id
                          AND c.result = 'оборван') AS dropped
FROM node_incident AS i
JOIN node AS n ON n.node_id = i.node_id
CROSS JOIN call AS c
GROUP BY n.name, i.started_at, i.ended_at;

-- Q4. Нагрузка операторов: принятые вызовы и средняя длительность.
SELECT o.login, o.full_name, COUNT(*) AS calls,
       ROUND(SUM(c.talk_s) / 60, 1) AS talk_min,
       ROUND(AVG(r.score), 0) AS quality
FROM call AS c
JOIN operator AS o ON o.operator_id = c.operator_id
LEFT JOIN quality_review AS r ON r.call_id = c.call_id
WHERE c.result = 'принят'
GROUP BY o.operator_id, o.login, o.full_name
ORDER BY calls DESC
LIMIT 5;

-- Q5. Почасовая интенсивность и нагрузка в эрлангах.
SELECT date_trunc('hour', offered_at)::time AS hour,
       COUNT(*) AS calls,
       ROUND(SUM(COALESCE(talk_s, 0)) / 3600, 2) AS erlang
FROM call
GROUP BY 1 ORDER BY 1;

-- Q6. Изменение данных: обращение передано на вторую линию.
UPDATE ticket SET status = 'передано', closed_at = NULL
WHERE ticket_id = (SELECT MIN(ticket_id) FROM ticket WHERE topic_id = 3);
SELECT status, COUNT(*) FROM ticket GROUP BY status ORDER BY status;
