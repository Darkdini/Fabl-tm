# -*- coding: utf-8 -*-
"""SQLite-хранилище: игроки, замки, здания, армии, походы, почта, чаты, альянсы."""
import sqlite3, os, threading

_local = threading.local()
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "world.db")

def conn():
    c = getattr(_local, "conn", None)
    if c is None:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        # autocommit: каждая операция коротка и атомарна, длинных транзакций
        # не держим — иначе параллельные потоки ловят "database is locked"
        c = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=15000")
        c.execute("PRAGMA foreign_keys=ON")
        _local.conn = c
    return c

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL COLLATE NOCASE,
    pass_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    race TEXT NOT NULL,
    created REAL NOT NULL,
    last_seen REAL NOT NULL DEFAULT 0,
    gold INTEGER NOT NULL DEFAULT 20,
    motto TEXT DEFAULT '',
    religion TEXT,
    alliance_id INTEGER,
    alliance_rank INTEGER DEFAULT 0,          -- 0 член, 1 офицер, 2 глава
    gen_xp INTEGER NOT NULL DEFAULT 0,
    gen_skill_points INTEGER NOT NULL DEFAULT 0,
    gen_assault INTEGER NOT NULL DEFAULT 0,
    gen_shield INTEGER NOT NULL DEFAULT 0,
    gen_logistics INTEGER NOT NULL DEFAULT 0,
    gen_plunder INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    losses INTEGER NOT NULL DEFAULT 0,
    raided REAL NOT NULL DEFAULT 0,           -- всего награблено
    banned INTEGER NOT NULL DEFAULT 0,
    wounded_until REAL NOT NULL DEFAULT 0,    -- генерал ранен до
    last_daily TEXT DEFAULT '',               -- дата последнего ежедневного бонуса
    daily_streak INTEGER NOT NULL DEFAULT 0,
    merchant_day TEXT DEFAULT '',             -- лимит НПЦ-купца
    merchant_used INTEGER NOT NULL DEFAULT 0,
    npc_wins INTEGER NOT NULL DEFAULT 0       -- разграблено руин
);
CREATE TABLE IF NOT EXISTS castles(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    x INTEGER NOT NULL, y INTEGER NOT NULL,
    is_capital INTEGER NOT NULL DEFAULT 1,
    wood REAL NOT NULL, stone REAL NOT NULL, iron REAL NOT NULL, food REAL NOT NULL,
    last_update REAL NOT NULL,
    stance TEXT NOT NULL DEFAULT 'wall',      -- оборонительная стойка
    UNIQUE(x, y)
);
CREATE TABLE IF NOT EXISTS buildings(
    castle_id INTEGER NOT NULL REFERENCES castles(id),
    layer TEXT NOT NULL,             -- castle | lands
    slot INTEGER NOT NULL,           -- индекс площадки
    bid TEXT NOT NULL,
    level INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(castle_id, layer, slot)
);
CREATE TABLE IF NOT EXISTS build_queue(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    castle_id INTEGER NOT NULL REFERENCES castles(id),
    layer TEXT NOT NULL, slot INTEGER NOT NULL,
    bid TEXT NOT NULL, to_level INTEGER NOT NULL,
    done_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS army(
    castle_id INTEGER NOT NULL REFERENCES castles(id),
    unit TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(castle_id, unit)
);
CREATE TABLE IF NOT EXISTS train_queue(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    castle_id INTEGER NOT NULL REFERENCES castles(id),
    unit TEXT NOT NULL, count INTEGER NOT NULL,
    done_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sciences(
    user_id INTEGER NOT NULL REFERENCES users(id),
    sid TEXT NOT NULL, level INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(user_id, sid)
);
CREATE TABLE IF NOT EXISTS sci_queue(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    sid TEXT NOT NULL, to_level INTEGER NOT NULL, done_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS artifacts(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    aid TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS marches(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,              -- attack | raid | spy | support | trade | return | expedition | settle | gift
    from_castle INTEGER NOT NULL,
    to_castle INTEGER,               -- NULL для экспедиций/поселения
    to_x INTEGER, to_y INTEGER,
    units TEXT NOT NULL,             -- JSON {unit: count}
    cargo TEXT NOT NULL DEFAULT '{}',-- JSON ресурсов
    meta TEXT NOT NULL DEFAULT '{}', -- JSON: formation, with_general и т.п.
    arrive_at REAL NOT NULL,
    owner_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reports(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,              -- battle | spy | trade | expedition | system
    title TEXT NOT NULL,
    body TEXT NOT NULL,              -- JSON с деталями
    created REAL NOT NULL,
    unread INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS mail(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id INTEGER NOT NULL,
    to_id INTEGER NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    created REAL NOT NULL,
    unread INTEGER NOT NULL DEFAULT 1,
    del_from INTEGER NOT NULL DEFAULT 0,
    del_to INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS chat(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL,           -- world | ally:<id> | pm:<a>:<b>
    user_id INTEGER NOT NULL,
    user_name TEXT NOT NULL,
    text TEXT NOT NULL,
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_channel ON chat(channel, id);
CREATE TABLE IF NOT EXISTS alliances(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL COLLATE NOCASE,
    tag TEXT UNIQUE NOT NULL COLLATE NOCASE,
    leader_id INTEGER NOT NULL,
    about TEXT DEFAULT '',
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ally_invites(
    alliance_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    created REAL NOT NULL,
    PRIMARY KEY(alliance_id, user_id)
);
CREATE TABLE IF NOT EXISTS market_offers(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    castle_id INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    give_res TEXT NOT NULL, give_amount INTEGER NOT NULL,
    want_res TEXT NOT NULL, want_amount INTEGER NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS gifts(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id INTEGER NOT NULL, to_id INTEGER NOT NULL,
    kind TEXT NOT NULL,              -- res | artifact | gold
    payload TEXT NOT NULL,           -- JSON
    message TEXT DEFAULT '',
    created REAL NOT NULL,
    claimed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS hall_of_fame(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,              -- battle | week_top
    title TEXT NOT NULL,
    body TEXT NOT NULL,              -- JSON
    score REAL NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS world_cells(
    x INTEGER NOT NULL, y INTEGER NOT NULL,
    terrain TEXT NOT NULL,           -- grass | wood | stone | mount | water
    npc TEXT,                        -- руины: JSON {level, respawn_at} или NULL
    PRIMARY KEY(x, y)
);
CREATE TABLE IF NOT EXISTS quests(
    user_id INTEGER NOT NULL,
    qid TEXT NOT NULL,
    claimed_at REAL NOT NULL,
    PRIMARY KEY(user_id, qid)
);
CREATE TABLE IF NOT EXISTS ally_relations(
    a INTEGER NOT NULL, b INTEGER NOT NULL,   -- id альянсов, a < b
    status TEXT NOT NULL,                     -- war | nap
    started_by INTEGER NOT NULL,              -- кто объявил (для войны)
    created REAL NOT NULL,
    PRIMARY KEY(a, b)
);
CREATE TABLE IF NOT EXISTS user_medals(
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    grade INTEGER NOT NULL,
    note TEXT DEFAULT '',
    created REAL NOT NULL,
    PRIMARY KEY(user_id, kind)
);
CREATE TABLE IF NOT EXISTS meta(
    k TEXT PRIMARY KEY,
    v TEXT NOT NULL
);
"""

# Колонки, добавленные после первого релиза: мигрируем старые базы.
MIGRATIONS = [
    ("users", "wounded_until", "REAL NOT NULL DEFAULT 0"),
    ("users", "last_daily", "TEXT DEFAULT ''"),
    ("users", "daily_streak", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "merchant_day", "TEXT DEFAULT ''"),
    ("users", "merchant_used", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "npc_wins", "INTEGER NOT NULL DEFAULT 0"),
    ("castles", "stance", "TEXT NOT NULL DEFAULT 'wall'"),
    ("marches", "meta", "TEXT NOT NULL DEFAULT '{}'"),
]

def init():
    c = conn()
    c.executescript(SCHEMA)
    for table, col, decl in MIGRATIONS:
        cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    c.commit()
