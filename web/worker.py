"""Run one conversion at a time and publish completed files to the library."""

from collections import deque
from datetime import UTC, datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4

from ytpiano2sheet import VIDEO_FORMAT, VIDEO_SORT
from web.backup import backup_library
from web.job_progress import parse_progress
from web.song_metadata import backfill_song_metadata, write_song_metadata
from web.source import VIDEO_EXTENSIONS, youtube_watch_url
from web.storage import data_directory, database, initialize, midi_file, safe_title

ROOT = Path(__file__).resolve().parents[1]
VIDEO_ID = re.compile(r'[\w-]{11}', re.ASCII)
YOUTUBE_RETRY_DELAY = 5 * 60
YOUTUBE_SUCCESS_DELAY = 2 * 60


class ConversionError(Exception):
    pass


class YouTubeForbidden(ConversionError):
    pass


def defer_youtube(db, available_at):
    db.execute("""
        INSERT INTO youtube_schedule(id, available_at) VALUES (1, ?)
        ON CONFLICT(id) DO UPDATE SET available_at=excluded.available_at
    """, (available_at,))


def update(root, job_id, state, *, error=None, title=None):
    with database(root) as db:
        db.execute("""
            UPDATE jobs SET failed_stage=CASE WHEN ?='failed' THEN state END,
                state=?, error=?, warning=NULL, title=COALESCE(?, title), progress=NULL WHERE id=?
        """, (state, state, error, title, job_id))


def record_progress(root, job_id, stage):
    last_phase, last_update = None, 0

    def record(line):
        nonlocal last_phase, last_update
        progress = parse_progress(line)
        if progress is None:
            return
        now = time.monotonic()
        if progress['phase'] == last_phase and now - last_update < 0.8:
            return
        with database(root) as db:
            db.execute('UPDATE jobs SET progress=? WHERE id=? AND state=?',
                       (json.dumps(progress), job_id, stage))
        last_phase, last_update = progress['phase'], now

    return record


def run_command(args, timeout, *, progress=None):
    head = []
    tail = deque(maxlen=12)
    limited = threading.Event()
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding='utf-8', errors='replace', start_new_session=True) as process:
        def kill():
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        def expire():
            limited.set()
            kill()

        timer = threading.Timer(timeout, expire)
        timer.start()
        try:
            for line in process.stdout:
                line = line.strip()[:500]
                if line.startswith('progress|'):
                    if progress:
                        progress(line)
                    continue
                if len(head) < 6:
                    head.append(line)
                else:
                    tail.append(line)
            result = process.wait()
        finally:
            timer.cancel()
            if process.poll() is None:
                kill()
        if limited.is_set():
            raise ConversionError('Le délai de traitement a été dépassé.')
        return result, '\n'.join(head + list(tail))


def youtube_failure(output, code):
    """Keep yt-dlp's relevant error and map common responses to specific guidance."""
    lines = output.splitlines()
    errors = [line for line in lines if line.startswith('ERROR:')]
    report = '\n'.join(errors or lines).lower()
    detail = errors[-1] if errors else ''
    if detail:
        detail = re.sub(r'https?://\S+', '[adresse masquée]', detail)
        detail = ''.join(char for char in detail if char.isprintable())[:360]
    if any(fragment in report for fragment in ('not a bot', 'sign in to confirm', 'login required')):
        message = 'YouTube demande une vérification ou une connexion. Utilise le formulaire d’envoi de vidéo.'
    elif 'http error 429' in report or 'too many requests' in report:
        message = 'Le serveur vidéo limite temporairement les requêtes (HTTP 429). Utilise le formulaire d’envoi de vidéo.'
    elif re.search(r'\b(?:http(?: error)?\s+403|403 forbidden)\b', report):
        return YouTubeForbidden(
            'Le serveur vidéo a refusé la requête (HTTP 403). La page YouTube peut rester visible dans ton navigateur.'
        ), detail
    elif any(fragment in report for fragment in ('requested format is not available', 'no video formats found', 'only images are available')):
        message = 'YouTube ne fournit aucun flux vidéo utilisable par le service pour ce lien.'
    elif 'private video' in report or 'video unavailable' in report:
        message = 'YouTube indique que la vidéo est privée ou indisponible pour le service.'
    elif 'larger than max-filesize' in report:
        message = 'La vidéo dépasse la limite de téléchargement de 512 Mio.'
    elif code == 0:
        message = 'yt-dlp a terminé sans fournir un fichier vidéo exploitable.'
    else:
        message = 'Téléchargement YouTube impossible.'
        if detail:
            message += ' ' + detail.removeprefix('ERROR:').strip()
    return ConversionError(message), detail


def acquire(root, video_id, *, refresh=False, progress=None):
    if not VIDEO_ID.fullmatch(video_id):
        raise ConversionError('Identifiant YouTube invalide.')
    folder = root / 'cache' / video_id
    marker = folder / 'complete.json'
    previous_video = None
    if marker.is_file():
        try:
            entry = json.loads(marker.read_text())
            filename = entry['file']
            cached = folder / filename
            if (re.fullmatch(r'video(?:-[a-f0-9]{32})?\.[a-z0-9]+', filename)
                    and cached.suffix in VIDEO_EXTENSIONS and cached.is_file() and cached.stat().st_size):
                title = entry['title']
                if not refresh:
                    return cached, title, 'youtube_cache'
                previous_video = cached
        except (ValueError, KeyError, TypeError):
            pass

    url = youtube_watch_url(video_id)
    with tempfile.TemporaryDirectory(dir=root / 'work') as temporary:
        temp = Path(temporary)
        code, output = run_command([
            sys.executable, '-m', 'yt_dlp', '--ignore-config', '--no-js-runtimes', '--no-playlist',
            '--progress', '--newline', '--progress-delta', '1',
            '--progress-template', 'download:progress|download|%(progress.downloaded_bytes)s|%(progress.total_bytes)s',
            '--socket-timeout', '20', '--retries', '0', '--extractor-retries', '0', '--fragment-retries', '0',
            '--abort-on-unavailable-fragments',
            '--max-filesize', '512M', '--no-write-playlist-metafiles', '--write-info-json',
            '--format', f'({VIDEO_FORMAT})[filesize<=?512M][filesize_approx<=?512M]',
            '--format-sort', ','.join(VIDEO_SORT), '--format-sort-force', '--merge-output-format', 'mkv',
            '--output', str(temp / 'video.%(ext)s'), '--', url,
        ], timeout=600, progress=progress)
        media = [path for path in temp.iterdir() if path.stem == 'video'
                 and path.suffix in VIDEO_EXTENSIONS and path.is_file() and path.stat().st_size]
        if code or len(media) != 1:
            error, detail = youtube_failure(output, code)
            print(f'YouTube {video_id} (yt-dlp {code}) — {detail or error}', file=sys.stderr, flush=True)
            raise error
        info = json.loads((temp / 'video.info.json').read_text(encoding='utf-8'))
        title = safe_title(info.get('title') or video_id)
        folder.mkdir(exist_ok=True)
        video = folder / f'video-{uuid4().hex}{media[0].suffix}'
        entry = temp / 'complete.json'
        entry.write_text(json.dumps({'title': title, 'file': video.name}), encoding='utf-8')
        media[0].replace(video)
        try:
            entry.replace(marker)
        except OSError:
            video.unlink(missing_ok=True)
            raise
        if previous_video is not None:
            try:
                previous_video.unlink(missing_ok=True)
            except OSError as err:
                print(f'Cache YouTube {video_id}: ancienne vidéo conservée ({err})', file=sys.stderr, flush=True)
        return video, title, 'youtube_download'


def has_audio(video):
    try:
        result = subprocess.run(
            ['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=index',
             '-of', 'csv=p=0', str(video)], capture_output=True, timeout=15, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return bool(result.stdout.strip())


def publish(root, job, target, title, warning):
    with database(root) as db:
        db.execute('BEGIN IMMEDIATE')
        previous_path = None
        if job['replaces'] is not None:
            song = db.execute("""
                SELECT id, midi_path FROM jobs
                WHERE id=? AND state='ready' AND replaces IS NULL
            """, (job['replaces'],)).fetchone()
            if song is None:
                raise ConversionError('Ce MIDI est introuvable.')
            previous_path = midi_file(root, song).relative_to(root / 'midi').as_posix()
            # Switch the catalog row to the new files together. A reader holding
            # the previous path can still finish using that version.
            db.execute("""
                UPDATE jobs SET midi_path=?, title=?, warning=?, keys=?, colors=?, lowest=?, anchor=?, keyboard_band=?,
                                video_path=?
                WHERE id=?
            """, (target.name, title, warning, job['keys'], job['colors'], job['lowest'],
                  job['anchor'], job['keyboard_band'], job['video_path'], song['id']))
        # Keep the previous path indexed so rebuilding this catalog won't import it.
        db.execute("""
            UPDATE jobs SET state='ready', midi_path=?, title=?, warning=?, progress=NULL WHERE id=?
        """, (previous_path, title, warning, job['id']))
        if job['kind'] == 'youtube' and job['video_path'] is None:
            defer_youtube(db, int(time.time()) + YOUTUBE_SUCCESS_DELAY)


def convert(root, job):
    job_id = job['id']
    title = job['title']
    temporary_upload = None
    if job['video_path'] is not None:
        video = root / 'uploads' / job['video_path']
        origin = 'upload'
    elif job['kind'] == 'youtube':
        video, title, origin = acquire(root, job['source'], refresh=bool(job['refresh_video']),
                                      progress=record_progress(root, job_id, 'downloading'))
    else:
        temporary_upload = root / 'uploads' / job_id / job['source']
        video = temporary_upload
        origin = 'upload'
    if origin == 'upload' and not video.is_file():
        raise ConversionError('Le fichier vidéo envoyé est introuvable.')
    update(root, job_id, 'converting', title=title)
    with tempfile.TemporaryDirectory(dir=root / 'work') as path:
        report_path = Path(path) / 'verification.json'
        arguments = [sys.executable, str(ROOT / 'ytpiano2sheet.py'), str(video), '-f', 'mid',
                     '-k', job['keys'], '-o', path, '--progress', '--verification-report', str(report_path)]
        if job['colors']:
            arguments.append('--color-tracks')
        for field in ('lowest', 'anchor', 'keyboard_band'):
            if job[field]:
                arguments.extend(('--' + field.replace('_', '-'), job[field]))
        code, output = run_command(arguments, timeout=1800, progress=record_progress(root, job_id, 'converting'))
        files = list(Path(path).rglob('*.mid'))
        if code or len(files) != 1:
            if 'keyboard calibration:' in output:
                detail = output.rsplit('keyboard calibration:', 1)[-1].splitlines()[0].strip()
                raise ConversionError(f'Calibration du clavier\u00a0: {detail}')
            raise ConversionError('Aucun MIDI généré. Vérifie que le clavier et les barres sont visibles.')
        midi = files[0]
        tracks = midi.with_suffix('.tracks.json')
        target = root / 'midi' / f'{job_id}.mid'
        report = json.loads(report_path.read_text(encoding='utf-8')) if report_path.is_file() else {}
        report.update(revision=job_id[:8], video_origin=origin, video_audio=has_audio(video))
        update(root, job_id, 'publishing', title=title)
        write_song_metadata(target, title, video_id=job['source'] if job['kind'] == 'youtube' else None,
                            verification=report)
        if tracks.is_file():
            tracks.replace(target.with_suffix('.tracks.json'))
        else:
            target.with_suffix('.tracks.json').unlink(missing_ok=True)
        midi.replace(target)
    warning = 'Octave estimée. Vérifie le registre dans le MIDI.' if 'keyboard octave is uncertain' in output else None
    publish(root, job, target, title, warning)
    if temporary_upload is not None:
        shutil.rmtree(temporary_upload.parent, ignore_errors=True)


def process_one(root):
    with database(root) as db:
        job = db.execute("""
            UPDATE jobs SET state=CASE WHEN kind='youtube' AND video_path IS NULL THEN 'downloading' ELSE 'converting' END,
                error=NULL, warning=NULL, failed_stage=NULL, progress=NULL
            WHERE id=(
                SELECT id FROM jobs
                WHERE state='queued' AND (
                    kind != 'youtube' OR video_path IS NOT NULL
                    OR COALESCE((SELECT available_at FROM youtube_schedule WHERE id=1), 0) <= ?
                )
                ORDER BY rowid LIMIT 1
            )
            RETURNING *
        """, (int(time.time()),)).fetchone()
    if job is None:
        return False
    try:
        convert(root, job)
    except YouTubeForbidden as err:
        delay = YOUTUBE_RETRY_DELAY * 2 ** job['youtube_retries']
        with database(root) as db:
            db.execute("""
                UPDATE jobs SET state='queued', error=?, progress=NULL, youtube_retries=youtube_retries+1
                WHERE id=?
            """, (str(err), job['id']))
            defer_youtube(db, int(time.time()) + delay)
    except ConversionError as err:
        update(root, job['id'], 'failed', error=str(err))
    except Exception as err:
        print(f"Conversion {job['id']}: {type(err).__name__}: {err}", file=sys.stderr, flush=True)
        update(root, job['id'], 'failed', error='Erreur interne pendant le traitement de la vidéo.')
    return True


def main():
    root = data_directory()
    initialize(root)
    with (root / 'worker.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with database(root) as db:
            db.execute("""
                UPDATE jobs SET state='queued', progress=NULL
                WHERE state IN ('downloading', 'converting', 'publishing')
            """)
        backfill_song_metadata(root)
        last_backup_day = None
        next_backup_check = 0
        while True:
            now = time.monotonic()
            today = datetime.now(UTC).date()
            if today != last_backup_day and now >= next_backup_check:
                next_backup_check = now + 60
                try:
                    snapshot = backup_library(root, today=today)
                    last_backup_day = today
                    if snapshot:
                        print(f'Sauvegarde SQLite créée : {snapshot.name}', flush=True)
                except (OSError, sqlite3.Error) as err:
                    print(f'Sauvegarde SQLite impossible : {err}', file=sys.stderr, flush=True)
            if not process_one(root):
                time.sleep(1)


if __name__ == '__main__':
    main()
