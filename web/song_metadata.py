"""Metadata stored next to a library MIDI for catalog recovery."""

import json
from pathlib import Path
import sys
import tempfile

from web.source import youtube_id, youtube_watch_url
from web.storage import database, midi_file, safe_title


def song_metadata_path(midi):
    return midi.with_name(midi.name + '.song.json')


def write_song_metadata(midi, title, *, video_id=None, verification=None):
    values = {'title': title}
    if video_id:
        values['youtube_url'] = youtube_watch_url(video_id)
    if verification:
        values['verification'] = verification
    target = song_metadata_path(midi)
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.song-', delete=False) as handle:
        temporary = Path(handle.name)
    try:
        temporary.write_text(json.dumps(values, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def song_details(midi):
    try:
        values = json.loads(song_metadata_path(midi).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        values = {}
    return values if isinstance(values, dict) else {}


def read_song_metadata(midi):
    values = song_details(midi)
    title = values.get('title')
    url = values.get('youtube_url')
    video_id = None
    if isinstance(url, str):
        try:
            video_id = youtube_id(url)
        except ValueError:
            pass
    return safe_title(title if isinstance(title, str) and title.strip() else midi.stem), video_id


def backfill_song_metadata(root):
    with database(root) as db:
        songs = db.execute("""
            SELECT id, title, kind, source, midi_path FROM jobs
            WHERE state='ready' AND replaces IS NULL AND (kind != 'import' OR midi_path IS NULL)
        """).fetchall()
    for song in songs:
        midi = midi_file(root, song)
        if not midi.is_file() or song_metadata_path(midi).exists():
            continue
        try:
            write_song_metadata(midi, song['title'], video_id=song['source'] if song['kind'] == 'youtube' else None)
        except OSError as err:
            print(f'Métadonnées non enregistrées pour {midi.name} : {err}', file=sys.stderr, flush=True)
