"""Run one conversion at a time and publish completed files to the library."""

from collections import deque
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

from ytpiano2sheet import VIDEO_FORMAT
from web.job_progress import parse_progress
from web.source import VIDEO_EXTENSIONS
from web.storage import data_directory, database, initialize, safe_title

ROOT = Path(__file__).resolve().parents[1]
VIDEO_ID = re.compile(r'[\w-]{11}', re.ASCII)


class ConversionError(Exception):
    pass


def update(root, job_id, state, *, error=None, warning=None, title=None):
    with database(root) as db:
        db.execute("""
            UPDATE jobs SET failed_stage=CASE WHEN ?='failed' THEN state END,
                state=?, error=?, warning=?, title=COALESCE(?, title), progress=NULL WHERE id=?
        """, (state, state, error, warning, title, job_id))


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
    elif 'http error 403' in report or '403 forbidden' in report:
        message = 'Le serveur vidéo a refusé la requête (HTTP 403). La page YouTube peut rester visible dans ton navigateur.'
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
    return message, detail


def acquire(root, video_id, *, progress=None):
    if not VIDEO_ID.fullmatch(video_id):
        raise ConversionError('Identifiant YouTube invalide.')
    folder = root / 'cache' / video_id
    marker = folder / 'complete.json'
    if marker.is_file():
        try:
            entry = json.loads(marker.read_text())
            filename = entry['file']
            cached = folder / filename
            if re.fullmatch(r'video\.[a-z0-9]+', filename) and cached.suffix in VIDEO_EXTENSIONS and cached.is_file() and cached.stat().st_size:
                return cached, entry['title']
        except (ValueError, KeyError, TypeError):
            pass

    url = f'https://www.youtube.com/watch?v={video_id}'
    with tempfile.TemporaryDirectory(dir=root / 'work') as temporary:
        temp = Path(temporary)
        code, output = run_command([
            sys.executable, '-m', 'yt_dlp', '--ignore-config', '--no-js-runtimes', '--no-playlist',
            '--progress', '--newline', '--progress-delta', '1',
            '--progress-template', 'download:progress|download|%(progress.downloaded_bytes)s|%(progress.total_bytes)s',
            '--socket-timeout', '20', '--retries', '0', '--extractor-retries', '0', '--fragment-retries', '0',
            '--max-filesize', '512M', '--no-write-playlist-metafiles', '--write-info-json',
            '--format', VIDEO_FORMAT, '--output', str(temp / 'video.%(ext)s'), '--', url,
        ], timeout=600, progress=progress)
        media = [path for path in temp.iterdir() if path.stem == 'video'
                 and path.suffix in VIDEO_EXTENSIONS and path.is_file() and path.stat().st_size]
        if code or len(media) != 1:
            message, detail = youtube_failure(output, code)
            print(f'YouTube {video_id} (yt-dlp {code}) — {detail or message}', file=sys.stderr, flush=True)
            raise ConversionError(message)
        info = json.loads((temp / 'video.info.json').read_text(encoding='utf-8'))
        title = safe_title(info.get('title') or video_id)
        folder.mkdir(exist_ok=True)
        video = folder / media[0].name
        media[0].replace(video)
        entry = temp / 'complete.json'
        entry.write_text(json.dumps({'title': title, 'file': video.name}), encoding='utf-8')
        entry.replace(marker)
        return video, title


def convert(root, job):
    job_id = job['id']
    title = job['title']
    upload = None
    if job['kind'] == 'youtube':
        video, title = acquire(root, job['source'], progress=record_progress(root, job_id, 'downloading'))
    else:
        upload = root / 'uploads' / job_id / job['source']
        video = upload
        if not video.is_file():
            raise ConversionError('Le fichier vidéo envoyé est introuvable.')
    update(root, job_id, 'converting', title=title)
    with tempfile.TemporaryDirectory(dir=root / 'work') as path:
        arguments = [sys.executable, str(ROOT / 'ytpiano2sheet.py'), str(video), '-f', 'mid',
                     '-k', job['keys'], '-o', path, '--progress']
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
        update(root, job_id, 'publishing', title=title)
        if tracks.is_file():
            tracks.replace(root / 'midi' / f'{job_id}.tracks.json')
        midi.replace(root / 'midi' / f'{job_id}.mid')
    warning = 'Octave estimée. Vérifie le registre dans le MIDI.' if 'keyboard octave is uncertain' in output else None
    update(root, job_id, 'ready', title=title, warning=warning)
    if upload is not None:
        shutil.rmtree(upload.parent, ignore_errors=True)


def process_one(root):
    with database(root) as db:
        job = db.execute("""
            UPDATE jobs SET state=CASE WHEN kind='youtube' THEN 'downloading' ELSE 'converting' END,
                error=NULL, warning=NULL, failed_stage=NULL, progress=NULL
            WHERE id=(SELECT id FROM jobs WHERE state='queued' ORDER BY created, rowid LIMIT 1)
            RETURNING *
        """).fetchone()
    if job is None:
        return False
    try:
        convert(root, job)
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
        while True:
            if not process_one(root):
                time.sleep(1)


if __name__ == '__main__':
    main()
