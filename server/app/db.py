"""SQLite storage. One connection per request (flask.g) or per thread."""
import os
import sqlite3
import threading

from flask import g

DATA_DIR = os.environ.get("DATA_DIR", "/config")
DB_PATH = os.path.join(DATA_DIR, "potarr.db")

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT UNIQUE NOT NULL COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  is_admin INTEGER NOT NULL DEFAULT 0,
  passkey TEXT UNIQUE NOT NULL,
  torznab_key TEXT UNIQUE NOT NULL,
  agent_token_hash TEXT UNIQUE,
  agent_name TEXT,
  agent_version TEXT,
  agent_status TEXT,
  agent_seen_at INTEGER,
  banned INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);

-- Passkeys de connexion (WebAuthn). users.passkey, elle, est la clé du tracker.
CREATE TABLE IF NOT EXISTS webauthn_keys (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  rp_id TEXT NOT NULL,
  credential_id TEXT UNIQUE NOT NULL,
  public_key TEXT NOT NULL,
  sign_count INTEGER NOT NULL DEFAULT 0,
  name TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  last_used_at INTEGER
);

CREATE TABLE IF NOT EXISTS invites (
  code TEXT PRIMARY KEY,
  note TEXT,
  created_at INTEGER NOT NULL,
  expires_at INTEGER,
  used_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  used_at INTEGER
);

CREATE TABLE IF NOT EXISTS torrents (
  id INTEGER PRIMARY KEY,
  info_hash TEXT UNIQUE NOT NULL,
  info_raw BLOB NOT NULL,
  name TEXT NOT NULL,
  size INTEGER NOT NULL,
  files INTEGER NOT NULL,
  group_key TEXT NOT NULL,
  source_hash TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS torrents_group ON torrents(group_key);

CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  local_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  title TEXT,
  year INTEGER,
  tmdb_id INTEGER,
  tvdb_id INTEGER,
  imdb_id TEXT,
  season INTEGER,
  episodes TEXT,
  release_name TEXT NOT NULL,
  size INTEGER NOT NULL,
  quality TEXT,
  resolution INTEGER,
  languages TEXT,
  source_hash TEXT,
  group_key TEXT NOT NULL,
  torrent_id INTEGER REFERENCES torrents(id) ON DELETE SET NULL,
  adopt_blocked INTEGER NOT NULL DEFAULT 0,
  added_at TEXT,
  updated_at INTEGER NOT NULL,
  UNIQUE(user_id, local_id)
);
CREATE INDEX IF NOT EXISTS items_torrent ON items(torrent_id);
CREATE INDEX IF NOT EXISTS items_group ON items(group_key);
CREATE INDEX IF NOT EXISTS items_tmdb ON items(kind, tmdb_id);
CREATE INDEX IF NOT EXISTS items_tvdb ON items(kind, tvdb_id);

CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY,
  torrent_id INTEGER NOT NULL REFERENCES torrents(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  requested_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  state TEXT NOT NULL DEFAULT 'queued',
  detail TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_user ON jobs(user_id, state);

CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  tmdb_id INTEGER,
  tvdb_id INTEGER,
  seasons TEXT,
  title TEXT,
  year INTEGER,
  state TEXT NOT NULL DEFAULT 'queued',
  detail TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS requests_user ON requests(user_id, state);

-- Historique des échanges, rempli par le tracker (history.py), gardé 90 jours.
CREATE TABLE IF NOT EXISTS transfers (
  id INTEGER PRIMARY KEY,
  info_hash TEXT NOT NULL,
  name TEXT NOT NULL,
  size INTEGER NOT NULL,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  state TEXT NOT NULL,
  first_left INTEGER NOT NULL,
  left_bytes INTEGER NOT NULL,
  speed INTEGER,
  started_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  finished_at INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS transfers_active ON transfers(info_hash, user_id) WHERE state='active';
CREATE INDEX IF NOT EXISTS transfers_hash ON transfers(info_hash, user_id);
CREATE INDEX IF NOT EXISTS transfers_started ON transfers(started_at);
CREATE TABLE IF NOT EXISTS transfer_sources (
  transfer_id INTEGER NOT NULL REFERENCES transfers(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  sent INTEGER NOT NULL DEFAULT 0,
  shared INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(transfer_id, user_id)
);

-- Casting (TMDB)
CREATE TABLE IF NOT EXISTS people (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  photo TEXT
);
CREATE TABLE IF NOT EXISTS credits (
  kind TEXT NOT NULL,
  ext_id TEXT NOT NULL,
  person_id INTEGER NOT NULL,
  role TEXT,
  position INTEGER NOT NULL,
  PRIMARY KEY (kind, ext_id, person_id)
);
CREATE INDEX IF NOT EXISTS credits_person ON credits(person_id);

CREATE TABLE IF NOT EXISTS meta (
  kind TEXT NOT NULL,
  ext_id TEXT NOT NULL,
  tmdb_id INTEGER,
  title TEXT,
  year INTEGER,
  overview TEXT,
  poster TEXT,
  fetched_at INTEGER NOT NULL,
  PRIMARY KEY (kind, ext_id)
);
"""

_init_lock = threading.Lock()


def connect() -> sqlite3.Connection:
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


# Colonnes ajoutées après la première version : ajoutées à la volée aux bases existantes.
MIGRATIONS = {
    "users": {"agent_url": "TEXT", "lang": "TEXT", "show_recent": "INTEGER", "seerr_url": "TEXT",
              "radarr_url": "TEXT", "sonarr_url": "TEXT", "totp_secret": "TEXT", "totp_pending": "TEXT",
              "totp_recovery": "TEXT", "totp_last": "INTEGER NOT NULL DEFAULT 0",
              "webauthn_id": "TEXT", "session_salt": "TEXT",
              "notify_url": "TEXT", "notify_kind": "TEXT", "notify_events": "TEXT", "notify_state": "TEXT", "notify_error": "TEXT"},
    "items": {"priority_at": "INTEGER", "slug": "TEXT", "rt": "INTEGER"},
    "requests": {"info_hash": "TEXT"},  # une release précise, au lieu du titre
    "meta": {"trailer": "TEXT",  # NULL = pas encore cherchée, "" = aucune
             "rating": "REAL", "votes": "INTEGER", "v": "INTEGER NOT NULL DEFAULT 0"},  # v : voir tmdb.VERSION
}


def init():
    with _init_lock:
        conn = connect()
        conn.executescript(SCHEMA)
        for table, cols in MIGRATIONS.items():
            have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for col, typ in cols.items():
                if col not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        conn.close()


def get() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect()
    return g.db


def close(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def setting(conn, key, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key, value):
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
