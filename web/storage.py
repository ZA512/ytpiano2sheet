"""Persistent jobs, MIDI files and per-user library data."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('youtube', 'upload', 'import')),
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    keys TEXT NOT NULL,
    colors INTEGER NOT NULL,
    lowest TEXT NOT NULL DEFAULT '',
    anchor TEXT NOT NULL DEFAULT '',
    keyboard_band TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'queued',
    error TEXT,
    warning TEXT,
    progress TEXT,
    failed_stage TEXT,
    youtube_retries INTEGER NOT NULL DEFAULT 0,
    midi_path TEXT,
    video_path TEXT,
    refresh_video INTEGER NOT NULL DEFAULT 0,
    replaces TEXT REFERENCES jobs(id),
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state, created);
CREATE UNIQUE INDEX IF NOT EXISTS imports_source ON jobs(source) WHERE kind = 'import';
CREATE INDEX IF NOT EXISTS youtube_source ON jobs(source) WHERE kind = 'youtube';
CREATE TABLE IF NOT EXISTS youtube_schedule (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    available_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (
    job_id TEXT NOT NULL REFERENCES jobs(id),
    username TEXT NOT NULL,
    opens INTEGER NOT NULL DEFAULT 0,
    favorite INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (job_id, username)
);
CREATE TABLE IF NOT EXISTS hand_choices (
    job_id TEXT NOT NULL REFERENCES jobs(id),
    username TEXT NOT NULL,
    track INTEGER NOT NULL,
    hand TEXT NOT NULL CHECK (hand IN ('', 'left', 'right')),
    PRIMARY KEY (job_id, username, track)
);
CREATE TABLE IF NOT EXISTS song_levels (
    job_id TEXT NOT NULL REFERENCES jobs(id),
    username TEXT NOT NULL,
    level TEXT NOT NULL CHECK (level IN ('', 'easy', 'intermediate', 'advanced')),
    PRIMARY KEY (job_id, username)
);
CREATE TABLE IF NOT EXISTS practice_loops (
    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    username TEXT NOT NULL,
    start REAL NOT NULL CHECK (start >= 0),
    end REAL CHECK (end > start),
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1) AND (enabled = 0 OR end IS NOT NULL)),
    PRIMARY KEY (job_id, username)
);
CREATE TABLE IF NOT EXISTS login_attempts (
    address TEXT PRIMARY KEY,
    since INTEGER NOT NULL,
    attempts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
    username TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_settings (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS midiano_links (
    token TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    username TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    fetched INTEGER NOT NULL DEFAULT 0
);
"""


def data_directory():
    return Path(os.environ.get('YTPIANO2SHEET_DATA', 'out/family')).resolve()


@contextmanager
def database(root):
    db = sqlite3.connect(root / 'library.sqlite3', timeout=20)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        with db:
            yield db
    finally:
        db.close()


def initialize(root):
    for directory in ('uploads', 'cache', 'midi', 'work'):
        (root / directory).mkdir(parents=True, exist_ok=True)
    with database(root) as db:
        db.execute('PRAGMA journal_mode = WAL')
        db.executescript(SCHEMA)
        db.execute('BEGIN IMMEDIATE')
        columns = {column['name'] for column in db.execute('PRAGMA table_info(jobs)')}
        if 'progress' not in columns:
            db.execute('ALTER TABLE jobs ADD COLUMN progress TEXT')
        if 'failed_stage' not in columns:
            db.execute('ALTER TABLE jobs ADD COLUMN failed_stage TEXT')
        if 'keyboard_band' not in columns:
            db.execute("ALTER TABLE jobs ADD COLUMN keyboard_band TEXT NOT NULL DEFAULT ''")
        if 'youtube_retries' not in columns:
            db.execute('ALTER TABLE jobs ADD COLUMN youtube_retries INTEGER NOT NULL DEFAULT 0')
        if 'midi_path' not in columns:
            db.execute('ALTER TABLE jobs ADD COLUMN midi_path TEXT')
        if 'video_path' not in columns:
            db.execute('ALTER TABLE jobs ADD COLUMN video_path TEXT')
        if 'refresh_video' not in columns:
            db.execute('ALTER TABLE jobs ADD COLUMN refresh_video INTEGER NOT NULL DEFAULT 0')
        if 'replaces' not in columns:
            db.execute('ALTER TABLE jobs ADD COLUMN replaces TEXT REFERENCES jobs(id)')
            db.execute("""
                UPDATE jobs AS pending SET replaces=(
                    SELECT id FROM jobs
                    WHERE kind='youtube' AND source=pending.source AND state='ready'
                    ORDER BY rowid DESC LIMIT 1
                )
                WHERE kind='youtube' AND state IN ('queued', 'downloading', 'converting', 'publishing')
            """)
        link_columns = {column['name'] for column in db.execute('PRAGMA table_info(midiano_links)')}
        if 'fetched' not in link_columns:
            db.execute('ALTER TABLE midiano_links ADD COLUMN fetched INTEGER NOT NULL DEFAULT 0')


def midi_file(root, song):
    return root / 'midi' / (song['midi_path'] or f"{song['id']}.mid")


def safe_title(text):
    text = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|｜：？＂／＼＊＜＞]', ' ', text)
    return ' '.join(text.split())[:180].strip(' .') or 'Morceau'


def song_filename(song):
    size = f" ({song['keys']} keys)" if song['keys'] not in ('', '88') else ''
    return f"{safe_title(song['title'])}{size}.mid"
