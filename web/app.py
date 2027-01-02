"""Authenticated family library and conversion queue."""

from argparse import ArgumentTypeError
from collections import defaultdict
from datetime import timedelta
from functools import partial
import io
import json
import os
from pathlib import Path
import secrets
import shutil
from sys import float_info
import time
from uuid import uuid4

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request,
                   send_file, session, url_for)
import mido
from werkzeug.security import check_password_hash, generate_password_hash

from web.accounts import MAX_PASSWORD_LENGTH, auth_configuration, minimum_password_length, stored_session_key
from web.difficulty import LEVELS, title_level
from web.i18n import browser_messages, preferred_language, translate, translate_job_message
from web.job_progress import job_view
from web.practice import piano_roll
from web.song_metadata import song_details
from web.source import MAX_YOUTUBE_LINKS, VIDEO_EXTENSIONS, YouTubeListError, youtube_ids
from web.storage import data_directory, database, initialize, midi_file, safe_title, song_filename
from ytpiano2sheet import HAND_NAMES, KEYBOARDS, calibration_note, keyboard_anchor, keyboard_band

STATES = {
    'queued': 'En attente', 'downloading': 'Téléchargement', 'converting': 'Conversion',
    'publishing': 'Ajout à la bibliothèque', 'ready': 'MIDI disponible', 'failed': 'Échec',
}
MAX_UPLOAD_MIB = 512
PUBLIC_AUTH_PAGES = {'login', 'setup_account'}
MIDIANO_ORIGIN = 'https://app.midiano.com'
MIDIANO_LINK_TTL = 120


def create_app(root=None, credentials=None):
    legacy_users, logins, session_key = auth_configuration(credentials)
    allowed_users = legacy_users.keys() | logins
    setup_users = logins - legacy_users.keys()
    password_minimum = minimum_password_length(os.environ)
    root = data_directory() if root is None else Path(root)
    initialize(root)
    missing_user_hash = generate_password_hash(secrets.token_hex(24))
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=session_key or stored_session_key(root),
        SESSION_COOKIE_NAME='piano_library',
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.environ.get('YTPIANO2SHEET_HTTPS') == '1',
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        MAX_CONTENT_LENGTH=MAX_UPLOAD_MIB * 1024**2,
        MAX_FORM_PARTS=24,
        MAX_FORM_MEMORY_SIZE=128 * 1024,
    )

    @app.context_processor
    def template_context():
        if 'csrf' not in session and (request.endpoint in PUBLIC_AUTH_PAGES or session.get('user') in allowed_users):
            session['csrf'] = secrets.token_urlsafe(32)
        return {
            'csrf': session.get('csrf', ''), 'username': session.get('user'), 'song_filename': song_filename,
            'language': g.language, 't': partial(translate, language=g.language),
            'messages': browser_messages(g.language),
            'midiano_url': MIDIANO_ORIGIN + '/',
        }

    @app.before_request
    def protect():
        g.language = preferred_language(request.accept_languages)
        endpoint = request.endpoint
        if endpoint in (None, 'health', 'static', 'midiano_file'):
            return
        if endpoint not in PUBLIC_AUTH_PAGES and session.get('user') not in allowed_users:
            if 'user' in session:
                session.clear()
            return redirect(url_for('login'))
        if request.method == 'POST':
            expected = session.get('csrf')
            token = request.headers.get('X-CSRF-Token') or request.form.get('csrf', '')
            if not expected or not secrets.compare_digest(expected.encode(), token.encode()):
                abort(400, 'Recharge la page avant de réessayer.')

    @app.after_request
    def security_headers(response):
        if request.endpoint != 'static':
            response.headers['Cache-Control'] = 'private, no-store'
            if response.mimetype in ('text/html', 'application/json'):
                response.headers['Content-Language'] = g.language
                response.vary.add('Accept-Language')
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'none'; object-src 'none'"
        )
        return response

    @app.errorhandler(413)
    def too_large(_):
        message = translate('La limite est de {size} Mio par envoi.', g.language, size=MAX_UPLOAD_MIB)
        return render_template('error.html', title='Fichier trop volumineux', message=message), 413

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(429)
    def show_error(err):
        message = err.description
        if message == type(err).description:
            message = {400: 'Demande invalide.', 404: 'Page introuvable.',
                       429: 'Trop de tentatives. Réessaie dans quelques minutes.'}[err.code]
        return render_template('error.html', title='Une erreur est survenue', message=message), err.code

    @app.get('/health')
    def health():
        return 'ok'

    def account_hash(username):
        if username in legacy_users:
            return legacy_users[username]
        if username in setup_users:
            with database(root) as db:
                row = db.execute('SELECT password_hash FROM accounts WHERE username=?', (username,)).fetchone()
            return row['password_hash'] if row else None
        return None

    def record_login_attempt():
        address = request.remote_addr or 'local'
        now = int(time.time())
        with database(root) as db:
            db.execute('DELETE FROM login_attempts WHERE since <= ?', (now - 600,))
            attempts = db.execute("""
                INSERT INTO login_attempts(address, since, attempts) VALUES (?, ?, 1)
                ON CONFLICT(address) DO UPDATE SET attempts=attempts+1 RETURNING attempts
            """, (address, now)).fetchone()[0]
        if attempts > 12:
            abort(429, 'Trop de tentatives. Réessaie dans quelques minutes.')

    def sign_in(username):
        with database(root) as db:
            db.execute('DELETE FROM login_attempts WHERE address=?', (request.remote_addr or 'local',))
        session.clear()
        session.permanent = True
        session['user'] = username
        return redirect(url_for('library'), code=303)

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if session.get('user') in allowed_users:
            return redirect(url_for('library'))
        if request.method == 'POST':
            record_login_attempt()
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            stored_hash = account_hash(username)
            if username in setup_users and stored_hash is None:
                return redirect(url_for('setup_account', account=username), code=303)
            if len(password) <= MAX_PASSWORD_LENGTH and check_password_hash(stored_hash or missing_user_hash, password) and stored_hash:
                return sign_in(username)
            flash('Identifiant ou mot de passe incorrect.', 'error')
        return render_template('login.html', setup_available=bool(setup_users), password_maximum=MAX_PASSWORD_LENGTH)

    @app.route('/setup', methods=['GET', 'POST'])
    def setup_account():
        if session.get('user') in allowed_users:
            return redirect(url_for('library'))
        if not setup_users:
            return redirect(url_for('login'))
        username = request.args.get('account', '')
        if request.method == 'POST':
            record_login_attempt()
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            confirmation = request.form.get('confirmation', '')
            unavailable = 'Cet identifiant ne peut pas être configuré ici. Essaie de te connecter.'
            if username not in setup_users or account_hash(username) is not None:
                flash(unavailable, 'error')
            elif not password_minimum <= len(password) <= MAX_PASSWORD_LENGTH:
                flash(translate('Utilise entre {minimum} et {maximum} caractères.', g.language,
                                minimum=password_minimum, maximum=MAX_PASSWORD_LENGTH), 'error')
            elif password != confirmation:
                flash('Les mots de passe diffèrent.', 'error')
            else:
                password_hash = generate_password_hash(password)
                with database(root) as db:
                    created = db.execute("""
                        INSERT INTO accounts(username, password_hash) VALUES (?, ?)
                        ON CONFLICT(username) DO NOTHING
                    """, (username, password_hash)).rowcount
                if created:
                    return sign_in(username)
                flash(unavailable, 'error')
        return render_template('login.html', setting_up=True, login_name=username,
                               password_minimum=password_minimum, password_maximum=MAX_PASSWORD_LENGTH)

    @app.post('/logout')
    def logout():
        session.clear()
        return redirect(url_for('login'), code=303)

    def metadata(song):
        path = midi_file(root, song).with_suffix('.tracks.json')
        return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []

    def verification(midi):
        report = song_details(midi).get('verification')
        return report if isinstance(report, dict) else {}

    @app.get('/')
    def library():
        username = session['user']
        with database(root) as db:
            songs = db.execute("""
                SELECT j.*, COALESCE(u.opens, 0) AS opens, COALESCE(u.favorite, 0) AS favorite, l.level
                FROM jobs AS j LEFT JOIN usage AS u ON u.job_id=j.id AND u.username=?
                LEFT JOIN song_levels AS l ON l.job_id=j.id AND l.username=?
                WHERE j.state='ready' AND j.replaces IS NULL ORDER BY j.created DESC, j.rowid DESC
            """, (username, username)).fetchall()
            activity = defaultdict(list)
            for info in db.execute('SELECT job_id, username, opens FROM usage WHERE opens>0 ORDER BY opens DESC, username'):
                activity[info['job_id']].append(info)
            hands = {(row['job_id'], row['track']): row['hand'] for row in
                     db.execute('SELECT job_id, track, hand FROM hand_choices WHERE username=?', (username,))}
        tracks = {}
        for song in songs:
            job_id = song['id']
            tracks[job_id] = [dict(track, hand=hands.get((job_id, track['track']), track['hand']))
                              for track in metadata(song)]
        return render_template('library.html', songs=songs, activity=activity, tracks=tracks,
                               levels=LEVELS, title_level=title_level,
                               verification={song['id']: verification(midi_file(root, song)) for song in songs},
                               video_extensions=sorted(VIDEO_EXTENSIONS),
                               job_message=partial(translate_job_message, language=g.language))

    def recent_jobs():
        with database(root) as db:
            rows = db.execute("""
                SELECT id, COALESCE(replaces, id) AS song_id,
                       title, CASE WHEN video_path IS NOT NULL THEN 'upload' ELSE kind END AS kind,
                       source, state, error, warning, failed_stage, progress, youtube_retries,
                       (SELECT available_at FROM youtube_schedule WHERE id=1) AS youtube_available_at
                FROM jobs AS job WHERE owner=? AND kind != 'import' AND state != 'removed'
                AND (replaces IS NULL OR state != 'ready' OR EXISTS (
                    SELECT 1 FROM jobs WHERE id=job.replaces AND state='ready'
                ))
                AND (state NOT IN ('ready', 'failed') OR id IN (
                    SELECT id FROM jobs WHERE owner=? AND kind != 'import' AND state IN ('ready', 'failed')
                    ORDER BY created DESC, rowid DESC LIMIT ?
                ))
                ORDER BY state IN ('ready', 'failed'), CASE WHEN state IN ('ready', 'failed') THEN -rowid ELSE rowid END
            """, (session['user'], session['user'], MAX_YOUTUBE_LINKS)).fetchall()
        now = int(time.time())
        return [job_view(row, g.language, now=now) for row in rows]

    @app.get('/convert')
    def conversion():
        return render_template('convert.html', jobs=recent_jobs(), sizes=KEYBOARDS,
                               extensions=sorted(VIDEO_EXTENSIONS), max_upload=MAX_UPLOAD_MIB,
                               max_links=MAX_YOUTUBE_LINKS)

    @app.get('/jobs')
    def jobs_status():
        jobs = recent_jobs()
        if request.accept_mimetypes.best == 'text/html':
            return render_template('job_list.html', jobs=jobs)
        return jsonify([{**job, 'label': translate('En pause' if job['wait'] else STATES[job['state']], g.language)}
                        for job in jobs])

    def queue_youtube(sources, settings, redo, *, replaces=None, title=None, video_path=None):
        added = existing = pending = 0
        with database(root) as db:
            db.execute('BEGIN IMMEDIATE')
            for source in sources:
                matches = db.execute("""
                    SELECT id, state, midi_path, title, video_path FROM jobs
                    WHERE kind='youtube' AND source=?
                    AND (state IN ('queued', 'downloading', 'converting', 'publishing')
                         OR (state='ready' AND replaces IS NULL))
                    ORDER BY rowid DESC
                """, (source,)).fetchall()
                ready = [job for job in matches if job['state'] == 'ready']
                available = next((job for job in ready if midi_file(root, job).is_file()), None)
                requested = next((job for job in ready if job['id'] == replaces), None)
                if replaces is not None and requested is None:
                    abort(404)
                if any(job['state'] != 'ready' for job in matches):
                    pending += 1
                elif not redo and available is not None:
                    existing += 1
                else:
                    replacement = requested or available or (ready[0] if ready else None)
                    target = replacement['id'] if replacement is not None else None
                    source_video = video_path or (replacement['video_path'] if replacement is not None else None)
                    job_title = title or (replacement['title'] if source_video and replacement is not None
                                          else f'Vidéo YouTube · {source}')
                    db.execute("""
                        INSERT INTO jobs(id, owner, kind, source, title, keys, colors, lowest, anchor, keyboard_band,
                                         replaces, video_path)
                        VALUES (?, ?, 'youtube', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (uuid4().hex, session['user'], source, job_title, *settings, target, source_video))
                    added += 1
        return added, existing, pending

    def save_upload(upload, folder):
        original = Path(upload.filename.replace(chr(92), '/')).name
        extension = Path(original).suffix.lower()
        if extension not in VIDEO_EXTENSIONS:
            raise ValueError('Format vidéo non pris en charge.')
        source = 'video' + extension
        folder.mkdir()
        upload.save(folder / source)
        if (folder / source).stat().st_size == 0:
            raise ValueError('Le fichier vidéo est vide.')
        return source, safe_title(Path(original).stem)

    @app.post('/convert')
    def submit_job():
        link = request.form.get('url', '').strip()
        upload = request.files.get('video')
        filename = upload.filename if upload else ''
        keys = request.form.get('keys', '61')
        lowest = request.form.get('lowest', '').strip()
        anchor = request.form.get('anchor', '').strip()
        band = request.form.get('keyboard_band', '').strip()
        colors = request.form.get('colors') == '1'
        folder = None
        existing = pending = 0
        try:
            if bool(link) == bool(filename):
                raise ValueError('Choisis un lien YouTube ou un fichier vidéo.')
            if keys not in KEYBOARDS:
                raise ValueError('Choisis une taille de clavier dans la liste.')
            if lowest:
                try:
                    calibration_note(lowest)
                except ValueError as err:
                    raise ValueError('Indique une note valide pour la touche la plus basse, par exemple G1.') from err
            if anchor:
                try:
                    keyboard_anchor(anchor)
                except ArgumentTypeError as err:
                    raise ValueError('Le repère doit avoir le format C4@404.') from err
            if band:
                try:
                    keyboard_band(band)
                except ArgumentTypeError as err:
                    raise ValueError('Indique le haut et le bas du clavier, par exemple 222:450 ou 30.5%:62%.') from err
            settings = (keys, colors, lowest, anchor, band)
            if link:
                added, existing, pending = queue_youtube(youtube_ids(link), settings, request.form.get('redo') == '1')
            else:
                job_id = uuid4().hex
                folder = root / 'uploads' / job_id
                source, title = save_upload(upload, folder)
                with database(root) as db:
                    db.execute("""
                        INSERT INTO jobs(id, owner, kind, source, title, keys, colors, lowest, anchor, keyboard_band)
                        VALUES (?, ?, 'upload', ?, ?, ?, ?, ?, ?, ?)
                    """, (job_id, session['user'], source, title, *settings))
                added = 1
        except YouTubeListError as err:
            flash(translate(str(err), g.language, **err.values), 'error')
        except ValueError as err:
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
            flash(str(err), 'error')
        except Exception:
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
            raise
        else:
            if added:
                message = 'Vidéo ajoutée à la file de conversion.' if added == 1 else translate(
                    '{count} vidéos ajoutées à la file de conversion.', g.language, count=added
                )
                flash(message, 'success')
            if existing:
                message = ('Ce MIDI est déjà dans la bibliothèque.' if existing == 1
                           else '{count} vidéos ont déjà un MIDI dans la bibliothèque.')
                flash(translate(message, g.language, count=existing))
            if pending:
                message = ('Cette vidéo est déjà dans la file de conversion.' if pending == 1
                           else '{count} vidéos sont déjà dans la file de conversion.')
                flash(translate(message, g.language, count=pending))
        return redirect(url_for('conversion'), code=303)

    @app.post('/songs/<job_id>/regenerate')
    def regenerate_song(job_id):
        with database(root) as db:
            song = db.execute("""
                SELECT source, title, keys, colors, lowest, anchor, keyboard_band FROM jobs
                WHERE id=? AND state='ready' AND kind='youtube' AND replaces IS NULL
            """, (job_id,)).fetchone()
        if song is None:
            abort(404)
        settings = (song['keys'] or '61', song['colors'], song['lowest'], song['anchor'], song['keyboard_band'])
        upload = request.files.get('video')
        if request.form.get('replace_video') == '1' and not (upload and upload.filename):
            flash('Choisis un fichier vidéo.', 'error')
            return redirect(url_for('library', _anchor=f'song-{job_id}'), code=303)
        folder = None
        added = 0
        try:
            video_path = None
            if upload and upload.filename:
                token = uuid4().hex
                folder = root / 'uploads' / token
                source, _ = save_upload(upload, folder)
                video_path = f'{token}/{source}'
            added, _, _ = queue_youtube([song['source']], settings, redo=True, replaces=job_id,
                                        title=song['title'], video_path=video_path)
        except ValueError as err:
            flash(str(err), 'error')
            return redirect(url_for('library', _anchor=f'song-{job_id}'), code=303)
        finally:
            if folder is not None and not added:
                shutil.rmtree(folder, ignore_errors=True)
        if added:
            flash('Vidéo ajoutée à la file de conversion.', 'success')
        else:
            flash('Cette vidéo est déjà dans la file de conversion.')
        return redirect(url_for('conversion'), code=303)

    def find_song(job_id):
        with database(root) as db:
            song = db.execute("""
                SELECT * FROM jobs WHERE id=? AND state='ready' AND replaces IS NULL
            """, (job_id,)).fetchone()
        if song is None or not midi_file(root, song).is_file():
            abort(404, 'Ce MIDI est introuvable.')
        return song

    @app.post('/songs/<job_id>/delete')
    def delete_song(job_id):
        with database(root) as db:
            db.execute('BEGIN IMMEDIATE')
            pending = db.execute("""
                SELECT 1 FROM jobs WHERE replaces=? AND state IN ('queued', 'downloading', 'converting', 'publishing')
            """, (job_id,)).fetchone()
            if pending:
                flash('Attends la fin de la reconversion avant de supprimer ce morceau.', 'error')
                return redirect(url_for('library', _anchor=f'song-{job_id}'), code=303)
            removed = db.execute("""
                UPDATE jobs SET state='removed' WHERE id=? AND state='ready' AND replaces IS NULL
            """, (job_id,)).rowcount
            if not removed:
                abort(404)
        flash('Morceau supprimé de la bibliothèque.', 'success')
        return redirect(url_for('library'), code=303)

    def count_open(db, job_id, username):
        db.execute("""
            INSERT INTO usage(job_id, username, opens) VALUES (?, ?, 1)
            ON CONFLICT(job_id, username) DO UPDATE SET opens=opens+1
        """, (job_id, username))

    @app.get('/songs/<job_id>/practice')
    def practice(job_id):
        song = find_song(job_id)
        with database(root) as db:
            catalog = db.execute("""
                SELECT id, title FROM jobs WHERE state='ready' AND replaces IS NULL
                ORDER BY created DESC, rowid DESC
            """).fetchall()
        return render_template('practice.html', song=song, catalog=catalog)

    @app.get('/songs/<job_id>/notes')
    def practice_notes(job_id):
        song = find_song(job_id)
        hands = {track['track']: track['hand'] for track in metadata(song)}
        username = session['user']
        with database(root) as db:
            hands.update((row['track'], row['hand']) for row in db.execute(
                'SELECT track, hand FROM hand_choices WHERE job_id=? AND username=?', (job_id, username),
            ))
            loop = db.execute(
                'SELECT start, end, enabled FROM practice_loops WHERE job_id=? AND username=?', (job_id, username),
            ).fetchone()
        try:
            path = midi_file(root, song)
            roll = piano_roll(mido.MidiFile(path), hands)
        except (OSError, ValueError, EOFError, ZeroDivisionError):
            abort(400, 'Impossible de lire ce MIDI.')
        if roll['timing'] and song['kind'] in ('youtube', 'upload'):
            roll['timing']['writtenTempo'] = False
        roll['loop'] = {**dict(loop), 'enabled': bool(loop['enabled'])} if loop else None
        roll['revision'] = verification(path).get('revision')
        return jsonify(roll)

    @app.post('/songs/<job_id>/practice/loop')
    def save_practice_loop(job_id):
        find_song(job_id)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            abort(400)
        start, end, enabled = (data.get(key) for key in ('start', 'end', 'enabled'))
        if (type(start) not in (int, float) or not 0 <= start <= float_info.max or type(enabled) is not bool
                or (end is None and enabled)
                or (end is not None and (type(end) not in (int, float) or not start < end <= float_info.max))):
            abort(400)
        with database(root) as db:
            db.execute("""
                INSERT INTO practice_loops(job_id, username, start, end, enabled) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(job_id, username) DO UPDATE SET start=excluded.start, end=excluded.end, enabled=excluded.enabled
            """, (job_id, session['user'], float(start), float(end) if end is not None else None, enabled))
        return '', 204

    def midi_response(db, song, username, *, attachment):
        path = midi_file(root, song)
        overrides = db.execute('SELECT track, hand FROM hand_choices WHERE job_id=? AND username=?',
                               (song['id'], username)).fetchall()
        contents = path
        if overrides:
            midi = mido.MidiFile(path)
            for change in overrides:
                if not 0 <= change['track'] < len(midi.tracks):
                    continue
                track = midi.tracks[change['track']]
                track[:] = [event for event in track if event.type != 'track_name']
                if change['hand']:
                    track.insert(0, mido.MetaMessage('track_name', name=HAND_NAMES[change['hand']]))
            contents = io.BytesIO()
            midi.save(file=contents)
            contents.seek(0)
        return send_file(contents, as_attachment=attachment, download_name=song_filename(song),
                         mimetype='audio/midi', conditional=False)

    @app.post('/songs/<job_id>/file')
    def song_file(job_id):
        song = find_song(job_id)
        username = session['user']
        with database(root) as db:
            response = midi_response(db, song, username, attachment=True)
            if request.form.get('share') != '1':
                count_open(db, job_id, username)
        return response

    @app.post('/songs/<job_id>/midiano')
    def midiano_link(job_id):
        find_song(job_id)
        now = int(time.time())
        token = secrets.token_urlsafe(24)
        with database(root) as db:
            db.execute('DELETE FROM midiano_links WHERE expires_at <= ?', (now,))
            db.execute('INSERT INTO midiano_links(token, job_id, username, expires_at) VALUES (?, ?, ?, ?)',
                       (token, job_id, session['user'], now + MIDIANO_LINK_TTL))
        return jsonify(path=url_for('midiano_file', token=token, filename='song.mid'),
                       status=url_for('midiano_status', token=token))

    @app.get('/player/midiano/<token>/status')
    def midiano_status(token):
        with database(root) as db:
            link = db.execute("""
                SELECT fetched FROM midiano_links WHERE token=? AND username=? AND expires_at>?
            """, (token, session['user'], int(time.time()))).fetchone()
        if link is None:
            abort(404)
        return jsonify(fetched=bool(link['fetched']))

    @app.route('/player/midiano/<token>/<filename>', methods=['GET', 'OPTIONS'], provide_automatic_options=False)
    def midiano_file(token, filename):
        if request.headers.get('Origin') != MIDIANO_ORIGIN:
            abort(404)
        if request.method == 'OPTIONS':
            return '', 204, {
                'Access-Control-Allow-Origin': MIDIANO_ORIGIN,
                'Access-Control-Allow-Methods': 'GET',
                'Access-Control-Allow-Private-Network': 'true',
            }
        if request.method != 'GET':
            abort(405)
        with database(root) as db:
            link = db.execute("""
                UPDATE midiano_links SET fetched=1 WHERE token=? AND expires_at>? AND fetched=0
                RETURNING job_id, username
            """, (token, int(time.time()))).fetchone()
            if link is None or link['username'] not in allowed_users:
                abort(404)
            song = find_song(link['job_id'])
            if filename != 'song.mid' and filename != song_filename(song):
                abort(404)
            response = midi_response(db, song, link['username'], attachment=False)
            count_open(db, song['id'], link['username'])
        response.headers['Access-Control-Allow-Origin'] = MIDIANO_ORIGIN
        response.vary.add('Origin')
        return response

    @app.post('/songs/<job_id>/opened')
    def opened(job_id):
        find_song(job_id)
        with database(root) as db:
            count_open(db, job_id, session['user'])
        return '', 204

    @app.post('/songs/<job_id>/favorite')
    def favorite(job_id):
        find_song(job_id)
        with database(root) as db:
            selected = db.execute("""
                INSERT INTO usage(job_id, username, favorite) VALUES (?, ?, 1)
                ON CONFLICT(job_id, username) DO UPDATE SET favorite=1-favorite RETURNING favorite
            """, (job_id, session['user'])).fetchone()[0]
        if request.accept_mimetypes.best == 'application/json':
            return jsonify(favorite=bool(selected))
        return redirect(url_for('library', _anchor=f'song-{job_id}'), code=303)

    @app.post('/songs/<job_id>/hands')
    def hands(job_id):
        song = find_song(job_id)
        edits = []
        for track in metadata(song):
            hand = request.form.get(f"track-{track['track']}", track['hand'])
            if hand not in ('', 'left', 'right'):
                abort(400, 'Choisis une main dans la liste.')
            if hand != track['hand']:
                edits.append((job_id, session['user'], track['track'], hand))
        with database(root) as db:
            db.execute('DELETE FROM hand_choices WHERE job_id=? AND username=?', (job_id, session['user']))
            db.executemany('INSERT INTO hand_choices VALUES (?, ?, ?, ?)', edits)
        flash('Tes choix de main ont été enregistrés.', 'success')
        return redirect(url_for('library', _anchor=f'song-{job_id}'), code=303)

    @app.post('/songs/<job_id>/level')
    def level(job_id):
        find_song(job_id)
        level = request.form.get('level')
        with database(root) as db:
            if level == 'auto':
                db.execute('DELETE FROM song_levels WHERE job_id=? AND username=?', (job_id, session['user']))
            elif level == '' or level in LEVELS:
                db.execute("""
                    INSERT INTO song_levels(job_id, username, level) VALUES (?, ?, ?)
                    ON CONFLICT(job_id, username) DO UPDATE SET level=excluded.level
                """, (job_id, session['user'], level))
            else:
                abort(400, 'Choisis un niveau dans la liste.')
        return redirect(url_for('library', _anchor=f'song-{job_id}'), code=303)

    return app
