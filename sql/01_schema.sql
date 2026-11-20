-- Учебная база данных процесса «Приём, маршрутизация и обработка
-- клиентских обращений». Запуск: psql -d contact_center -f sql/01_schema.sql

CREATE TABLE client (
    client_id     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    phone_hash    CHAR(16) NOT NULL UNIQUE,  -- хеш номера, не сам номер
    segment       VARCHAR(20) NOT NULL
        CHECK (segment IN ('частный', 'корпоративный')),
    rec_consent   BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE queue (
    queue_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code          VARCHAR(20) NOT NULL UNIQUE,
    name          VARCHAR(80) NOT NULL,
    sl_target     NUMERIC(3, 2) NOT NULL DEFAULT 0.80,
    sl_seconds    INTEGER NOT NULL DEFAULT 20
);

CREATE TABLE operator (
    operator_id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    login         VARCHAR(10) NOT NULL UNIQUE,
    full_name     VARCHAR(80) NOT NULL,
    role          VARCHAR(30) NOT NULL
        CHECK (role IN ('оператор', 'старший смены', 'специалист 2 линии'))
);

CREATE TABLE operator_skill (
    operator_id   INTEGER NOT NULL REFERENCES operator (operator_id),
    queue_id      INTEGER NOT NULL REFERENCES queue (queue_id),
    level         SMALLINT NOT NULL CHECK (level BETWEEN 1 AND 3),
    PRIMARY KEY (operator_id, queue_id)
);

CREATE TABLE shift (
    shift_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operator_id   INTEGER NOT NULL REFERENCES operator (operator_id),
    starts_at     TIMESTAMPTZ NOT NULL,
    ends_at       TIMESTAMPTZ NOT NULL,
    CHECK (ends_at > starts_at)
);

CREATE TABLE node (
    node_id       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          VARCHAR(20) NOT NULL UNIQUE,
    role          VARCHAR(20) NOT NULL
        CHECK (role IN ('sbc', 'pbx', 'api', 'lb', 'db', 'mon')),
    address       INET NOT NULL
);

CREATE TABLE node_incident (
    incident_id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    node_id       INTEGER NOT NULL REFERENCES node (node_id),
    started_at    TIMESTAMPTZ NOT NULL,
    ended_at      TIMESTAMPTZ,
    description   TEXT NOT NULL
);

CREATE TABLE topic (
    topic_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          VARCHAR(80) NOT NULL UNIQUE
);

CREATE TABLE ticket (
    ticket_id     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id     INTEGER NOT NULL REFERENCES client (client_id),
    topic_id      INTEGER NOT NULL REFERENCES topic (topic_id),
    status        VARCHAR(20) NOT NULL
        CHECK (status IN ('открыто', 'передано', 'решено')),
    created_at    TIMESTAMPTZ NOT NULL,
    closed_at     TIMESTAMPTZ
);

CREATE TABLE call (
    call_id       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    call_code     VARCHAR(12) NOT NULL UNIQUE,
    client_id     INTEGER REFERENCES client (client_id),
    queue_id      INTEGER NOT NULL REFERENCES queue (queue_id),
    node_id       INTEGER NOT NULL REFERENCES node (node_id),
    operator_id   INTEGER REFERENCES operator (operator_id),
    ticket_id     INTEGER REFERENCES ticket (ticket_id),
    offered_at    TIMESTAMPTZ NOT NULL,
    wait_s        NUMERIC(7, 1),
    talk_s        NUMERIC(7, 1),
    result        VARCHAR(20) NOT NULL
        CHECK (result IN ('принят', 'сброшен', 'не принят', 'оборван'))
);

CREATE TABLE call_event (
    event_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    call_id       INTEGER NOT NULL REFERENCES call (call_id),
    event_type    VARCHAR(10) NOT NULL,
    occurred_at   TIMESTAMPTZ NOT NULL
);

CREATE TABLE recording (
    recording_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    call_id       INTEGER NOT NULL UNIQUE REFERENCES call (call_id),
    storage_path  TEXT NOT NULL,
    keep_until    DATE NOT NULL
);

CREATE TABLE quality_review (
    review_id     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    call_id       INTEGER NOT NULL REFERENCES call (call_id),
    reviewer_id   INTEGER NOT NULL REFERENCES operator (operator_id),
    score         SMALLINT NOT NULL CHECK (score BETWEEN 0 AND 100),
    politeness_ok BOOLEAN NOT NULL,
    comment       TEXT
);

-- Промежуточная таблица для загрузки журнала вызовов.
CREATE UNLOGGED TABLE call_stage (
    ts TIMESTAMPTZ, call_id TEXT, event TEXT, node TEXT, queue TEXT,
    agent TEXT, wait_s NUMERIC, talk_s NUMERIC
);

CREATE INDEX call_offered_idx ON call (offered_at);
CREATE INDEX call_event_call_idx ON call_event (call_id);
