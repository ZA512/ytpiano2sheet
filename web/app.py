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
import time
from uuid import uuid4

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request,
                   send_file, session, url_for)
import mido
from werkzeug.security import check_password_hash, generate_password_hash

from web.i18n import browser_messages, preferred_language, translate, translate_job_message
from web.job_progress import job_view
from web.source import VIDEO_EXTENSIONS, youtube_id
from web.storage import data_directory, database, initialize, safe_title, song_filename
from ytpiano2sheet import HAND_NAMES, KEYBOARDS, calibration_note, keyboard_anchor, keyboard_band

STATES = {
    'queued': 'En attente', 'downloading': 'Téléchargement', 'converting': 'Conversion',
    'publishing': 'Ajout à la bibliothèque', 'ready': 'MIDI disponible', 'failed': 'Échec',
}
MAX_UPLOAD_MIB = 512


def create_app(root=None, credentials=None):
    if credentials is None:
        auth_json = os.environ.get('YTPIANO2SHEET_AUTH_JSON')
        if auth_json:
            credentials = json.loads(auth_json)
        else:
            path = Path(os.environ.get('YTPIANO2SHEET_USERS', 'config/users.json'))
            credentials = json.loads(path.read_text(encoding='utf-8'))
    users = credentials['users']
    if not users or any(not isinstance(value, str) or not value.startswith('scrypt:') for value in users.values()):
        raise ValueError('Définis au moins un compte avec la commande web.manage user.')
    if len(credentials['session_key']) < 32:
        raise ValueError('La clé de session doit contenir au moins 32 caractères.')
    root = data_directory() if root is None else Path(root)
    initialize(root)
    missing_user_hash = generate_password_hash(secrets.token_hex(24))
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=credentials['session_key'],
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
        if 'csrf' not in session and (request.endpoint == 'login' or session.get('user') in users):
            session['csrf'] = secrets.token_urlsafe(32)
        return {
            'csrf': session.get('csrf', ''), 'username': session.get('user'), 'song_filename': song_filename,
            'language': g.language, 't': partial(translate, language=g.language),
            'messages': browser_messages(g.language),
        }

    @app.before_request
    def protect():
        g.language = preferred_language(request.accept_languages)
        endpoint = request.endpoint
        if endpoint in (None, 'health', 'static'):
            return
        if endpoint != 'login' and session.get('user') not in users:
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

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if session.get('user') in users:
            return redirect(url_for('library'))
        if request.method == 'POST':
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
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
            if len(password) <= 1024 and check_password_hash(users.get(username, missing_user_hash), password) and username in users:
                with database(root) as db:
                    db.execute('DELETE FROM login_attempts WHERE address=?', (address,))
                session.clear()
                session.permanent = True
                session['user'] = username
                return redirect(url_for('library'), code=303)
            flash('Identifiant ou mot de passe incorrect.', 'error')
        return render_template('login.html')

    @app.post('/logout')
    def logout():
        session.clear()
        return redirect(url_for('login'), code=303)

    def metadata(job_id):
        path = root / 'midi' / f'{job_id}.tracks.json'
        return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []

    @app.get('/')
    def library():
        username = session['user']
        with database(root) as db:
            songs = db.execute("""
                SELECT j.*, COALESCE(u.opens, 0) AS opens, COALESCE(u.favorite, 0) AS favorite
                FROM jobs AS j LEFT JOIN usage AS u ON u.job_id=j.id AND u.username=?
                WHERE j.state='ready' ORDER BY j.created DESC, j.rowid DESC
            """, (username,)).fetchall()
            activity = defaultdict(list)
            for info in db.execute('SELECT job_id, username, opens FROM usage WHERE opens>0 ORDER BY opens DESC, username'):
                activity[info['job_id']].append(info)
            hands = {(row['job_id'], row['track']): row['hand'] for row in
                     db.execute('SELECT job_id, track, hand FROM hand_choices WHERE username=?', (username,))}
        tracks = {}
        for song in songs:
            job_id = song['id']
            tracks[job_id] = [dict(track, hand=hands.get((job_id, track['track']), track['hand']))
                              for track in metadata(job_id)]
        return render_template('library.html', songs=songs, activity=activity, tracks=tracks,
                               job_message=partial(translate_job_message, language=g.language))

    def recent_jobs():
        with database(root) as db:
            rows = db.execute("""
                SELECT id, title, kind, source, state, error, warning, failed_stage, progress
                FROM jobs WHERE owner=? AND kind != 'import'
                ORDER BY created DESC, rowid DESC LIMIT 20
            """, (session['user'],)).fetchall()
        return [job_view(row, g.language) for row in rows]

    @app.get('/convert')
    def conversion():
        return render_template('convert.html', jobs=recent_jobs(), sizes=KEYBOARDS,
                               extensions=sorted(VIDEO_EXTENSIONS), max_upload=MAX_UPLOAD_MIB)

    @app.get('/jobs')
    def jobs_status():
        jobs = recent_jobs()
        if request.accept_mimetypes.best == 'text/html':
            return render_template('job_list.html', jobs=jobs)
        return jsonify([{**job, 'label': translate(STATES[job['state']], g.language)} for job in jobs])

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
        job_id = uuid4().hex
        folder = None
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
            if link:
                kind, source = 'youtube', youtube_id(link)
                title = f'Vidéo YouTube · {source}'
            else:
                original = Path(filename.replace(chr(92), '/')).name
                extension = Path(original).suffix.lower()
                if extension not in VIDEO_EXTENSIONS:
                    raise ValueError('Format vidéo non pris en charge.')
                kind, source = 'upload', 'video' + extension
                title = safe_title(Path(original).stem)
                folder = root / 'uploads' / job_id
                folder.mkdir()
                upload.save(folder / source)
                if (folder / source).stat().st_size == 0:
                    raise ValueError('Le fichier vidéo est vide.')
            with database(root) as db:
                db.execute("""
                    INSERT INTO jobs(id, owner, kind, source, title, keys, colors, lowest, anchor, keyboard_band)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (job_id, session['user'], kind, source, title, keys, colors, lowest, anchor, band))
        except ValueError as err:
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
            flash(str(err), 'error')
        except Exception:
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
            raise
        else:
            flash('Vidéo ajoutée à la file de conversion.', 'success')
        return redirect(url_for('conversion'), code=303)

    def find_song(job_id):
        with database(root) as db:
            song = db.execute("SELECT * FROM jobs WHERE id=? AND state='ready'", (job_id,)).fetchone()
        if song is None or not (root / 'midi' / f'{job_id}.mid').is_file():
            abort(404, 'Ce MIDI est introuvable.')
        return song

    def count_open(job_id):
        with database(root) as db:
            db.execute("""
                INSERT INTO usage(job_id, username, opens) VALUES (?, ?, 1)
                ON CONFLICT(job_id, username) DO UPDATE SET opens=opens+1
            """, (job_id, session['user']))

    @app.post('/songs/<job_id>/file')
    def song_file(job_id):
        song = find_song(job_id)
        path = root / 'midi' / f'{job_id}.mid'
        with database(root) as db:
            overrides = db.execute('SELECT track, hand FROM hand_choices WHERE job_id=? AND username=?',
                                   (job_id, session['user'])).fetchall()
        contents = path
        if overrides:
            midi = mido.MidiFile(path)
            for change in overrides:
                track = midi.tracks[change['track']]
                track[:] = [event for event in track if event.type != 'track_name']
                if change['hand']:
                    track.insert(0, mido.MetaMessage('track_name', name=HAND_NAMES[change['hand']]))
            contents = io.BytesIO()
            midi.save(file=contents)
            contents.seek(0)
        response = send_file(contents, as_attachment=True, download_name=song_filename(song),
                             mimetype='audio/midi', conditional=False)
        if request.form.get('share') != '1':
            count_open(job_id)
        return response

    @app.post('/songs/<job_id>/opened')
    def opened(job_id):
        find_song(job_id)
        count_open(job_id)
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
        find_song(job_id)
        edits = []
        for track in metadata(job_id):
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

    return app
