CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    phone TEXT NOT NULL UNIQUE,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- В базе хранится только SHA-256 токена: утечка базы не даёт готовых сессий.
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL
);

-- Один календарь на администратора; slug — часть публичной ссылки /c/{slug}.
CREATE TABLE IF NOT EXISTS calendars (
    id INTEGER PRIMARY KEY,
    owner_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
    slug TEXT NOT NULL UNIQUE,
    business_name TEXT,
    booking_format TEXT NOT NULL CHECK (booking_format IN ('individual', 'group')),
    capacity INTEGER NOT NULL CHECK (capacity >= 1),
    timezone TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Недельный шаблон: строка есть только для рабочих дней. weekday: 0 — понедельник.
CREATE TABLE IF NOT EXISTS working_hours (
    calendar_id INTEGER NOT NULL REFERENCES calendars(id) ON DELETE CASCADE,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    PRIMARY KEY (calendar_id, weekday)
);

-- Слот не хранится отдельной таблицей: он вычисляется из шаблона,
-- а запись ссылается на него парой (дата, время начала) в часовом поясе календаря.
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY,
    calendar_id INTEGER NOT NULL REFERENCES calendars(id),
    client_id INTEGER NOT NULL REFERENCES users(id),
    slot_date TEXT NOT NULL,
    slot_time TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')),
    created_at TEXT NOT NULL,
    cancelled_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS bookings_one_active_per_client
    ON bookings (calendar_id, slot_date, slot_time, client_id) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS bookings_by_slot ON bookings (calendar_id, slot_date, slot_time, status);
CREATE INDEX IF NOT EXISTS bookings_by_client ON bookings (client_id);

-- Transactional outbox: событие пишется в той же транзакции, что и запись,
-- а отправляет его фоновый воркер с повторами.
CREATE TABLE IF NOT EXISTS webhook_outbox (
    id INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'delivered', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT NOT NULL,
    last_error TEXT,
    created_at TEXT NOT NULL,
    delivered_at TEXT
);

CREATE INDEX IF NOT EXISTS webhook_outbox_due ON webhook_outbox (status, next_attempt_at);

-- Хранилище имитации внешней системы (эндпоинт /mock/webhook).
CREATE TABLE IF NOT EXISTS mock_received_webhooks (
    id INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    payload TEXT NOT NULL,
    received_at TEXT NOT NULL
);
