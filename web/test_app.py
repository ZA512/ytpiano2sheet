"""Family flow against SQLite and the real offline conversion worker."""

from collections import Counter
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import date
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch
from yt_dlp import YoutubeDL, parse_options

import cv2
from dotenv import dotenv_values
import mido
import numpy as np
from werkzeug.security import generate_password_hash

from test_ytpiano2sheet import FPS, H, NOTES, TOP, W, frame
from web.app import MIDIANO_ORIGIN, create_app
from web.backup import backup_library
from web.difficulty import title_level
from web.manage import add_user, rebuild_library
from web.song_metadata import backfill_song_metadata, song_metadata_path
from web.source import youtube_id
from web.storage import SCHEMA, database, initialize
from web.worker import ConversionError, acquire, process_one, youtube_failure
from ytpiano2sheet import fold


class FamilyAppTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        password = generate_password_hash('phrase de test familiale')
        self.app = create_app(self.root, {'session_key': 'x' * 64, 'users': {'alice': password, 'bob': password}})
        self.app.testing = True

    def sign_in(self, name):
        client = self.app.test_client()
        self.assertEqual(client.get('/').status_code, 302)
        self.assertEqual(client.get('/login').status_code, 200)
        self.assertEqual(client.get('/favicon.ico').status_code, 404)
        result = self.post(client, '/login', username=name, password='phrase de test familiale')
        self.assertEqual(result.status_code, 303)
        self.assertEqual(client.get('/').status_code, 200)
        return client

    def post(self, client, endpoint, **data):
        with client.session_transaction() as session:
            token = session['csrf']
        return client.post(endpoint, data={'csrf': token, **data})

    def test_browser_languages_and_localized_job_status(self):
        english = {'Accept-Language': 'de-DE,en-GB;q=0.9,fr;q=0.4'}
        french = {'Accept-Language': 'fr-CA,en;q=0.5'}
        client = self.app.test_client()
        for headers, language, title in (
            (english, 'en', 'Sign in'),
            (french, 'fr', 'Connexion'),
            ({'Accept-Language': 'de, en;q=0'}, 'fr', 'Connexion'),
        ):
            with self.subTest(headers=headers):
                page = client.get('/login', headers=headers)
                self.assertEqual(page.headers['Content-Language'], language)
                self.assertIn('Accept-Language', page.vary)
                self.assertIn(f'<html lang="{language}">', page.text)
                self.assertIn(f'<h1>{title}</h1>', page.text)

        alice = self.sign_in('alice')
        self.assertIn('The library is empty', alice.get('/', headers=english).text)
        self.post(alice, '/convert', url='https://invalid.example')
        self.assertIn('Paste a link to a YouTube video.', alice.get('/convert', headers=english).text)
        self.post(alice, '/convert', url='https://youtu.be/abcdefghijk')
        queued = alice.get('/jobs', headers=english).get_json()[0]
        self.assertEqual(queued['title'], 'YouTube video · abcdefghijk')
        self.assertEqual(queued['steps'][0]['label'], 'Download')
        with database(self.root) as db:
            db.execute("UPDATE jobs SET state='converting', title='Étude familiale', progress=?",
                       (json.dumps({'phase': 'read', 'current': 2400, 'total': 3000}),))
        progress = alice.get('/jobs', headers={**english, 'Accept': 'text/html'}).text
        self.assertIn('Étude familiale', progress)
        self.assertIn('80% · 2,400 / 3,000 frames', progress)
        self.assertIn('Adding to library', progress)

        with database(self.root) as db:
            db.execute("UPDATE jobs SET state='failed', failed_stage='downloading', error=?",
                       ('Téléchargement YouTube impossible. HTTP 401',))
        self.assertEqual(alice.get('/jobs', headers=english).get_json()[0]['error'],
                         'Could not download the YouTube video. HTTP 401')
        self.assertEqual(alice.get('/jobs', headers=french).get_json()[0]['error'],
                         'Téléchargement YouTube impossible. HTTP 401')
        with database(self.root) as db:
            db.execute("UPDATE jobs SET state='ready', error=NULL, warning=?",
                       ('Octave estimée. Vérifie le registre dans le MIDI.',))
        library = alice.get('/', headers=english).text
        self.assertIn('Étude familiale', library)
        self.assertIn('The octave was estimated.', library)
        self.assertIn('1 song', library)

    def test_dotenv_accounts_keep_existing_settings_and_log_in(self):
        path = self.root / '.env'
        path.write_text("YTPIANO2SHEET_PORT=8090\nKEEP='literal-$value'\n", encoding='utf-8')
        with patch('web.manage.getpass', return_value='phrase de test familiale'), redirect_stdout(StringIO()):
            add_user('alice', env_file=path)
            first = json.loads(dotenv_values(path, interpolate=False)['YTPIANO2SHEET_AUTH_JSON'])
            add_user('bob', env_file=path)
        settings = dotenv_values(path, interpolate=False)
        auth = settings['YTPIANO2SHEET_AUTH_JSON']
        accounts = json.loads(auth)
        self.assertEqual(settings['YTPIANO2SHEET_PORT'], '8090')
        self.assertEqual(settings['KEEP'], 'literal-$value')
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(accounts['session_key'], first['session_key'])
        self.assertEqual(accounts['users']['alice'], first['users']['alice'])
        self.assertNotIn('phrase de test familiale', path.read_text())
        with patch.dict(os.environ, {'YTPIANO2SHEET_AUTH_JSON': auth}):
            self.app = create_app(self.root)
        self.sign_in('alice')
        self.sign_in('bob')

    def test_password_minimum_can_be_configured_for_account_setup(self):
        path = self.root / '.env'
        setting = 'YTPIANO2SHEET_MIN_PASSWORD_LENGTH'
        with patch.dict(os.environ):
            os.environ.pop(setting, None)
            with patch('web.manage.getpass', return_value='tulipe'):
                with self.assertRaisesRegex(SystemExit, 'au moins 12 caractères'):
                    add_user('alice', env_file=path)
            self.assertFalse(path.exists())

        path.write_text(f'{setting}=6\n', encoding='utf-8')
        with patch.dict(os.environ, {setting: '12'}):
            with patch('web.manage.getpass', return_value='court'):
                with self.assertRaisesRegex(SystemExit, 'au moins 6 caractères'):
                    add_user('alice', env_file=path)
            with patch('web.manage.getpass', return_value='tulipe'), redirect_stdout(StringIO()):
                add_user('alice', env_file=path)

        settings = dotenv_values(path, interpolate=False)
        self.assertEqual(settings[setting], '6')
        app = create_app(self.root, json.loads(settings['YTPIANO2SHEET_AUTH_JSON']))
        client = app.test_client()
        client.get('/login')
        self.assertEqual(self.post(client, '/login', username='alice', password='tulipe').status_code, 303)

        with patch.dict(os.environ, {setting: '6'}):
            with patch('web.manage.getpass', return_value='tulipe'), redirect_stdout(StringIO()):
                add_user('bob', env_file=self.root / 'temporary.env')

        with patch('web.manage.getpass') as prompt:
            path.write_text(f'{setting}=0\n', encoding='utf-8')
            with self.assertRaisesRegex(SystemExit, f'{setting} doit être un entier'):
                add_user('alice', env_file=path)
            prompt.assert_not_called()

    def test_first_sign_in_sets_password_for_listed_accounts_without_auth_json(self):
        variables = {
            'YTPIANO2SHEET_LOGINS': 'alice, bob, charlie',
            'YTPIANO2SHEET_MIN_PASSWORD_LENGTH': '6',
            'YTPIANO2SHEET_AUTH_JSON': '',
            'YTPIANO2SHEET_USERS': str(self.root / 'absent.json'),
        }
        with patch.dict(os.environ, variables):
            app = create_app(self.root)
        client = app.test_client()
        self.assertIn('Première connexion', client.get('/login').text)
        result = self.post(client, '/login', username='alice', password='tulipe')
        self.assertEqual(result.status_code, 303)
        self.assertEqual(result.location, '/setup?account=alice')
        english_setup = client.get(result.location, headers={'Accept-Language': 'en'}).text
        self.assertIn('First sign-in', english_setup)
        self.assertIn('At least 6 characters.', english_setup)
        self.assertIn('value="alice"', english_setup)
        self.assertEqual(client.get('/').status_code, 302)
        self.assertEqual(client.post('/setup', data={'username': 'alice', 'password': 'tulipe'}).status_code, 400)
        for username, password, confirmation, message in (
            ('unlisted', 'tulipe', 'tulipe', 'Cet identifiant ne peut pas être configuré ici.'),
            ('alice', 'court', 'court', 'Utilise entre 6 et 1024 caractères.'),
            ('alice', 'tulipe', 'clavier', 'Les mots de passe diffèrent.'),
        ):
            result = self.post(client, '/setup', username=username, password=password, confirmation=confirmation)
            self.assertIn(message, result.text)
            self.assertEqual(client.get('/').status_code, 302)

        for username in ('alice', 'bob', 'charlie'):
            client = app.test_client()
            client.get('/setup')
            self.assertEqual(self.post(client, '/setup', username=username,
                                       password='tulipe', confirmation='tulipe').status_code, 303)
            self.assertEqual(client.get('/').status_code, 200)
        with database(self.root) as db:
            hashes = {row['username']: row['password_hash'] for row in db.execute('SELECT * FROM accounts')}
        self.assertEqual(set(hashes), {'alice', 'bob', 'charlie'})
        self.assertTrue(all(value.startswith('scrypt:') for value in hashes.values()))

        with patch.dict(os.environ, {**variables, 'YTPIANO2SHEET_LOGINS': 'alice,charlie',
                                     'YTPIANO2SHEET_MIN_PASSWORD_LENGTH': '12'}):
            restarted = create_app(self.root)
        self.assertEqual(restarted.secret_key, app.secret_key)
        client = restarted.test_client()
        client.get('/setup')
        self.assertIn('Cet identifiant ne peut pas être configuré ici.',
                      self.post(client, '/setup', username='alice', password='nouveau-secret',
                                confirmation='nouveau-secret').text)
        self.assertEqual(self.post(client, '/login', username='bob', password='tulipe').status_code, 200)
        self.assertEqual(self.post(client, '/login', username='alice', password='tulipe').status_code, 303)

    def test_web_setup_cannot_replace_a_legacy_password(self):
        old_password = 'phrase de test familiale'
        credentials = {'session_key': 'x' * 64, 'users': {'alice': generate_password_hash(old_password)}}
        with patch.dict(os.environ, {'YTPIANO2SHEET_LOGINS': 'alice,bob'}):
            self.app = create_app(self.root, credentials)
        client = self.app.test_client()
        client.get('/setup')
        self.assertIn('Cet identifiant ne peut pas être configuré ici.',
                      self.post(client, '/setup', username='alice', password='nouveau-secret',
                                confirmation='nouveau-secret').text)
        self.sign_in('alice')

    def test_upload_and_family_library(self):
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        self.assertEqual(alice.post('/convert', data={'url': 'https://youtu.be/abcdefghijk'}).status_code, 400)
        video = self.root / 'synth.mp4'
        writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*'mp4v'), FPS, (W, H))
        self.assertTrue(writer.isOpened())
        rng = np.random.default_rng(42)
        for i in range(10 * FPS):
            original = frame(i, rng, two_colors=True)
            stacked = np.full_like(original, 8)
            stacked[:340] = original[TOP - 220:]
            stacked[344:464] = original[TOP:] * 0.8
            writer.write(stacked)
        writer.release()
        result = self.post(alice, '/convert', video=(BytesIO(video.read_bytes()), 'Étude familiale.mp4'),
                           keys='61', colors='1', keyboard_band='220:340')
        self.assertEqual(result.status_code, 303)
        queued = alice.get('/jobs').get_json()[0]
        self.assertEqual([step['status'] for step in queued['steps']], ['done', 'pending', 'pending'])
        self.assertEqual(queued['steps'][0]['label'], 'Envoi du fichier')
        self.assertTrue(process_one(self.root))
        with database(self.root) as db:
            job = db.execute('SELECT * FROM jobs').fetchone()
        self.assertEqual(job['state'], 'ready', job['error'])
        self.assertEqual(job['owner'], 'alice')
        self.assertEqual(job['keyboard_band'], '220:340')
        complete = alice.get('/jobs').get_json()[0]
        self.assertEqual([step['status'] for step in complete['steps']], ['done', 'done', 'done'])
        self.assertIsNone(complete['progress'])
        job_id = job['id']
        details = json.loads((self.root / 'midi' / f'{job_id}.mid.song.json').read_text(encoding='utf-8'))
        self.assertEqual(details['title'], 'Étude familiale')
        self.assertEqual(details['verification']['revision'], job_id[:8])
        self.assertIn('visual_merged', details['verification'])
        self.assertEqual(details['verification']['video_width'], W)
        self.assertEqual(details['verification']['video_height'], H)
        self.assertEqual(details['verification']['video_fps'], FPS)
        self.assertFalse(details['verification']['video_audio'])
        midi = mido.MidiFile(self.root / 'midi' / f'{job_id}.mid')
        expected = Counter(p for _, _, p in fold([(start, start + duration, pitch) for start, duration, pitch in NOTES], 36, 96))
        actual = Counter(event.note for track in midi.tracks for event in track if event.type == 'note_on' and event.velocity)
        self.assertEqual(actual, expected)
        song = f'/songs/{job_id}'
        page = bob.get('/').get_data(as_text=True)
        self.assertIn('Étude familiale', page)
        self.assertIn('Ajouté par alice', page)
        tracks = json.loads((self.root / 'midi' / f'{job_id}.tracks.json').read_text())
        self.assertEqual(len([track for track in tracks if track['color']]), 2, tracks)
        self.post(alice, f'{song}/hands', **{f"track-{tracks[0]['track']}": 'right'})
        self.post(alice, f'{song}/favorite')
        with self.post(alice, f'{song}/file') as downloaded:
            self.assertEqual(downloaded.status_code, 200)
            self.assertIn('familiale', downloaded.headers['Content-Disposition'])
            self.assertEqual(mido.MidiFile(file=BytesIO(downloaded.data)).tracks[tracks[0]['track']].name, 'Right hand')
        with self.post(bob, f'{song}/file', share='1') as prepared:
            self.assertEqual(prepared.status_code, 200)
        with database(self.root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM usage').fetchone()[0], 1)
        self.assertEqual(self.post(bob, f'{song}/opened').status_code, 204)
        with database(self.root) as db:
            usage = [tuple(row) for row in db.execute('SELECT username, opens, favorite FROM usage ORDER BY username')]
        self.assertEqual(usage, [('alice', 1, 1), ('bob', 1, 0)])
        self.assertIn('2 ouvertures', bob.get('/').get_data(as_text=True))

    def test_youtube_queue_and_cache(self):
        alice = self.sign_in('alice')
        video_id = 'abcdefghijk'
        self.assertEqual(youtube_id(f'https://www.youtube.com/shorts/{video_id}?share=1'), video_id)
        with self.assertRaises(ValueError):
            youtube_id(f'https://youtube.com@another.example/watch?v={video_id}')
        with self.assertRaises(ValueError):
            youtube_id('https://www.youtube.com/playlist?list=abcdef')
        self.assertEqual(self.post(alice, '/convert', url=f'https://youtu.be/{video_id}', keys='61').status_code, 303)

        def download(command, timeout, *, progress):
            self.assertEqual(command[-1], f'https://www.youtube.com/watch?v={video_id}')
            self.assertIn('--no-playlist', command)
            self.assertIn('--abort-on-unavailable-fragments', command)
            dest = Path(command[command.index('--output') + 1]).parent
            (dest / 'video.mkv').write_bytes(b'test video')
            (dest / 'video.info.json').write_text('{"title":"Titre original"}')
            return 0, ''

        with patch('web.worker.run_command', side_effect=download) as run:
            video, title, origin = acquire(self.root, video_id)
            self.assertEqual(title, 'Titre original')
            self.assertEqual(origin, 'youtube_download')
            self.assertEqual(acquire(self.root, video_id), (video, title, 'youtube_cache'))
            self.assertEqual(run.call_count, 1)
            fresh, _, fresh_origin = acquire(self.root, video_id, refresh=True)
            self.assertEqual(fresh_origin, 'youtube_download')
            self.assertNotEqual(fresh, video)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(acquire(self.root, video_id), (fresh, title, 'youtube_cache'))
            options = parse_options([*run.call_args.args[0][3:-2], '--skip-download', '--quiet']).ydl_opts
        with patch('web.worker.run_command', return_value=(1, 'ERROR: unavailable fragment')), redirect_stderr(StringIO()):
            with self.assertRaises(ConversionError):
                acquire(self.root, video_id, refresh=True)
        self.assertEqual(acquire(self.root, video_id), (fresh, title, 'youtube_cache'))

        formats = [
            {'format_id': '1080p-avc', 'width': 1920, 'height': 1080, 'fps': 60,
             'vcodec': 'avc1', 'acodec': 'mp4a', 'ext': 'mp4', 'quality': 9},
            {'format_id': '2160p-vp9', 'width': 3840, 'height': 2160, 'fps': 30,
             'vcodec': 'vp9', 'acodec': 'none', 'ext': 'webm', 'quality': 1},
            {'format_id': 'oversize', 'width': 7680, 'height': 4320, 'fps': 30, 'filesize': 2**30,
             'vcodec': 'av01', 'acodec': 'none', 'ext': 'mp4'},
            {'format_id': 'audio', 'vcodec': 'none', 'acodec': 'opus', 'ext': 'webm'},
        ]
        for index, variant in enumerate(formats):
            variant['url'] = f'https://example.invalid/{index}'
        with YoutubeDL(options) as downloader:
            selected = downloader.process_ie_result({
                'id': video_id, 'title': 'Synthetic format inventory', 'extractor': 'offline', 'formats': formats,
            }, download=False)
        self.assertEqual(selected['format_id'], '2160p-vp9+audio')
        self.assertEqual(selected['ext'], 'mkv')
        with database(self.root) as db:
            queued = db.execute("SELECT kind, source, state FROM jobs").fetchone()
        self.assertEqual(tuple(queued), ('youtube', video_id, 'queued'))

    def test_midiano_link_serves_one_midi_without_requiring_browser_session(self):
        alice = self.sign_in('alice')
        job_id = 'midiano-song'
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES (?, 'alice', 'import', 'test-hash', 'Étude familiale', '61', 0, 'ready')
            """, (job_id,))
            db.execute("INSERT INTO hand_choices VALUES (?, 'alice', 0, 'left')", (job_id,))
        midi = mido.MidiFile()
        midi.add_track().append(mido.Message('note_on', note=60))
        midi.save(self.root / 'midi' / f'{job_id}.mid')
        library = alice.get('/').text
        self.assertIn('title="Mes ouvertures">Ouvertures', library)
        controls = ('data-favorite-form', 'data-download-form', 'local-player-link', 'data-midiano=',
                    'data-symplethesia', '<details class="song-details">')
        self.assertEqual(list(map(library.index, controls)), sorted(map(library.index, controls)))
        self.assertIn('title="Ouvrir ce MIDI dans Midiano"', library)
        self.assertIn('title="Ouvrir Symplethesia et télécharger le MIDI"', library)
        self.assertNotIn('data-player-help', library)

        endpoint = f'/songs/{job_id}/midiano'
        player = self.app.test_client()
        self.assertEqual(player.post(endpoint).status_code, 302)
        self.assertEqual(alice.post(endpoint).status_code, 400)
        link = self.post(alice, endpoint).get_json()
        path, status = link['path'], link['status']
        self.assertTrue(path.endswith('/song.mid'))
        self.assertEqual(player.get(status).status_code, 302)
        self.assertEqual(self.sign_in('bob').get(status).status_code, 404)
        self.assertEqual(alice.get(status).get_json(), {'fetched': False})
        self.assertEqual(player.get(path).status_code, 404)
        self.assertEqual(player.get(path, headers={'Origin': 'https://other.example'}).status_code, 404)
        cors = {'Origin': MIDIANO_ORIGIN}
        preflight = player.options(path, headers={**cors, 'Access-Control-Request-Method': 'GET'})
        self.assertEqual(preflight.status_code, 204)
        self.assertEqual(preflight.headers['Access-Control-Allow-Origin'], MIDIANO_ORIGIN)

        with player.get(path, headers=cors) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, 'audio/midi')
            self.assertEqual(response.headers['Access-Control-Allow-Origin'], MIDIANO_ORIGIN)
            self.assertIn('no-store', response.headers['Cache-Control'])
            self.assertEqual(mido.MidiFile(file=BytesIO(response.data)).tracks[0].name, 'Left hand')
        self.assertEqual(alice.get(status).get_json(), {'fetched': True})
        self.assertEqual(player.get(path, headers=cors).status_code, 404)

        expired = self.post(alice, endpoint).get_json()
        with database(self.root) as db:
            self.assertEqual(tuple(db.execute('SELECT username, opens FROM usage').fetchone()), ('alice', 1))
            db.execute('UPDATE midiano_links SET expires_at=0')
        self.assertEqual(player.get(expired['path'], headers=cors).status_code, 404)
        self.assertEqual(alice.get(expired['status']).status_code, 404)

    def test_practice_loads_the_song_with_tempo_and_per_user_hand_choices(self):
        song_id = 'practice-song'
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES (?, 'alice', 'import', 'practice', 'Étude', '61', 0, 'ready')
            """, (song_id,))
            db.execute("INSERT INTO hand_choices VALUES (?, 'alice', 1, 'right')", (song_id,))
        midi = mido.MidiFile(ticks_per_beat=480)
        conductor = midi.add_track()
        conductor.append(mido.MetaMessage('time_signature', numerator=3, denominator=4))
        conductor.append(mido.MetaMessage('set_tempo', tempo=1000000, time=480))
        notes = midi.add_track('Left hand')
        notes.append(mido.Message('note_on', note=60, velocity=70))
        notes.append(mido.Message('note_on', note=60, velocity=0, time=960))
        midi.save(self.root / 'midi' / f'{song_id}.mid')
        play = f'/songs/{song_id}/practice'
        data = f'/songs/{song_id}/notes'
        guest = self.app.test_client()
        self.assertEqual(guest.get(play).status_code, 302)
        self.assertEqual(guest.get(data).status_code, 302)
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        self.assertIn(play, alice.get('/').text)
        self.assertIn('Boucle A–B', alice.get(play).text)
        roll = alice.get(data).get_json()
        piano_notes = roll['notes']
        self.assertEqual(piano_notes, [{'start': 0, 'end': 1.5, 'pitch': 60, 'velocity': 70, 'hand': 'right'}])
        self.assertEqual(roll['timing']['tempos'][-1], {'time': 0.5, 'beat': 1, 'microseconds': 1000000})
        self.assertEqual(roll['timing']['meters'][0]['numerator'], 3)
        self.assertEqual(bob.get(data).get_json()['notes'][0]['hand'], 'left')
        self.assertEqual(alice.get('/songs/absent/notes').status_code, 404)

    def test_practice_loop_is_remembered_per_account_and_song(self):
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        with database(self.root) as db:
            db.executemany("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES (?, 'alice', 'import', ?, 'Étude', '61', 0, 'ready')
            """, [('one', 'source-one'), ('two', 'source-two')])
        for song_id in ('one', 'two'):
            mido.MidiFile().save(self.root / 'midi' / f'{song_id}.mid')

        def save(client, song_id, state):
            with client.session_transaction() as session:
                token = session['csrf']
            return client.post(f'/songs/{song_id}/practice/loop', json=state, headers={'X-CSRF-Token': token})

        first = {'start': 0, 'end': None, 'enabled': False}
        self.assertEqual(alice.post('/songs/one/practice/loop', json=first).status_code, 400)
        self.assertEqual(save(alice, 'one', first).status_code, 204)
        self.assertEqual(alice.get('/songs/one/notes').get_json()['loop'], first)

        loop = {'start': 3.25, 'end': 8.44, 'enabled': True}
        self.assertEqual(save(alice, 'one', loop).status_code, 204)
        self.assertEqual(self.sign_in('alice').get('/songs/one/notes').get_json()['loop'], loop)
        self.assertIsNone(alice.get('/songs/two/notes').get_json()['loop'])
        self.assertIsNone(bob.get('/songs/one/notes').get_json()['loop'])

        self.assertEqual(save(bob, 'one', {'start': 0, 'end': 1, 'enabled': True}).status_code, 204)
        disabled = {**loop, 'enabled': False}
        self.assertEqual(save(alice, 'one', disabled).status_code, 204)
        self.assertEqual(save(alice, 'one', {**loop, 'end': 1}).status_code, 400)
        self.assertEqual(save(alice, 'one', {**loop, 'start': 10**400}).status_code, 400)
        self.assertEqual(alice.get('/songs/one/notes').get_json()['loop'], disabled)
        self.assertEqual(bob.get('/songs/one/notes').get_json()['loop']['end'], 1)

    def test_title_levels_and_personal_overrides(self):
        self.assertEqual(title_level('Étude (Easy Piano Tutorial)'), 'easy')
        self.assertEqual(title_level('Piano Tutorial Medium'), 'intermediate')
        self.assertEqual(title_level('Easy on Me'), '')
        self.assertEqual(title_level('Étude (Easy to Advanced)'), '')
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES ('levels', 'alice', 'import', 'levels', 'Étude (Facile)', '61', 0, 'ready')
            """)
        mido.MidiFile().save(self.root / 'midi' / 'levels.mid')
        endpoint = '/songs/levels/level'
        self.assertIn('data-level="easy"', alice.get('/').text)
        self.assertEqual(self.post(alice, endpoint, level='advanced').status_code, 303)
        self.assertIn('data-level="advanced"', alice.get('/').text)
        self.assertIn('data-level="easy"', bob.get('/').text)
        self.assertEqual(self.post(alice, endpoint, level='').status_code, 303)
        self.assertIn('data-level=""', alice.get('/').text)
        self.assertEqual(self.post(alice, endpoint, level='auto').status_code, 303)
        self.assertIn('data-level="easy"', alice.get('/').text)
        self.assertEqual(self.post(alice, endpoint, level='invalid').status_code, 400)

    def test_youtube_list_validates_before_adding_and_preserves_order(self):
        alice = self.sign_in('alice')
        urls = [f'https://youtu.be/{number:011d}' for number in range(25)]
        invalid = '\n'.join((urls[0], '', 'https://other.example/video'))
        self.post(alice, '/convert', url=invalid)
        self.assertIn('Le lien YouTube à la ligne 3 est invalide.', alice.get('/convert').text)
        self.assertEqual(alice.get('/jobs').get_json(), [])

        self.post(alice, '/convert', url='\n'.join([*urls[:1], urls[0] + '?si=test', '', *urls[1:]]), keys='49')
        self.assertIn('25 vidéos ajoutées à la file de conversion.', alice.get('/convert').text)
        jobs = alice.get('/jobs').get_json()
        self.assertEqual([job['title'] for job in jobs], [f'Vidéo YouTube · {number:011d}' for number in range(25)])
        with database(self.root) as db:
            self.assertEqual([row['keys'] for row in db.execute('SELECT keys FROM jobs')], ['49'] * 25)

    def test_existing_youtube_videos_are_skipped_unless_a_redo_is_requested(self):
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES ('existing', 'alice', 'youtube', 'abcdefghijk', 'Morceau', '61', 0, 'ready')
            """)
        mido.MidiFile().save(self.root / 'midi' / 'existing.mid')
        alias = 'https://www.youtube.com/watch?v=abcdefghijk&list=example'
        self.post(bob, '/convert', url=alias)
        self.assertIn('Ce MIDI est déjà dans la bibliothèque.', bob.get('/convert').text)
        with patch('web.worker.run_command') as run:
            self.assertFalse(process_one(self.root))
            run.assert_not_called()

        self.post(bob, '/convert', url=f'{alias}\nhttps://youtu.be/lmnopqrstuv')
        self.assertIn('Ce MIDI est déjà dans la bibliothèque.', bob.get('/convert').text)
        self.assertEqual([job['title'] for job in bob.get('/jobs').get_json()], ['Vidéo YouTube · lmnopqrstuv'])
        self.post(alice, '/convert', url='https://youtu.be/lmnopqrstuv')
        self.assertIn('Cette vidéo est déjà dans la file de conversion.', alice.get('/convert').text)

        self.post(bob, '/convert', url=alias, redo='1', keys='49')
        self.assertIn('Vidéo ajoutée à la file de conversion.', bob.get('/convert').text)
        with database(self.root) as db:
            versions = [tuple(row) for row in db.execute(
                "SELECT owner, state, keys, replaces, refresh_video FROM jobs WHERE source='abcdefghijk' ORDER BY rowid"
            )]
        self.assertEqual(versions, [('alice', 'ready', '61', None, 0), ('bob', 'queued', '49', 'existing', 1)])
        self.assertTrue((self.root / 'midi' / 'existing.mid').is_file())

    def test_library_can_regenerate_youtube_with_the_previous_settings(self):
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, lowest, anchor, keyboard_band, state)
                VALUES ('song', 'alice', 'youtube', 'abcdefghijk', 'Morceau', '49', 1, 'C2', 'C4@404', '30.5%:62%', 'ready'),
                       ('restored', 'import', 'youtube', 'lmnopqrstuv', 'Morceau restauré', '', 0, '', '', '', 'ready'),
                       ('manual', 'alice', 'import', 'hash', 'MIDI importé', '', 0, '', '', '', 'ready')
            """)
        for song_id in ('song', 'restored', 'manual'):
            mido.MidiFile().save(self.root / 'midi' / f'{song_id}.mid')
        library = alice.get('/').text
        self.assertIn('action="/songs/song/regenerate"', library)
        self.assertNotIn('action="/songs/manual/regenerate"', library)
        self.assertEqual(self.app.test_client().post('/songs/song/regenerate').status_code, 302)
        self.assertEqual(bob.post('/songs/song/regenerate').status_code, 400)
        self.assertEqual(self.post(bob, '/songs/manual/regenerate').status_code, 404)

        result = self.post(bob, '/songs/song/regenerate')
        self.assertEqual((result.status_code, result.location), (303, '/convert'))
        self.assertIn('Vidéo ajoutée à la file de conversion.', bob.get('/convert').text)
        self.post(alice, '/songs/song/regenerate')
        self.assertIn('Cette vidéo est déjà dans la file de conversion.', alice.get('/convert').text)
        self.assertEqual(self.post(bob, '/songs/restored/regenerate').status_code, 303)
        with database(self.root) as db:
            queued = [tuple(row) for row in db.execute("""
                SELECT owner, source, title, keys, colors, lowest, anchor, keyboard_band, replaces FROM jobs
                WHERE state='queued' ORDER BY rowid
            """)]
            self.assertEqual(db.execute("SELECT state FROM jobs WHERE id='song'").fetchone()[0], 'ready')
        self.assertEqual(queued, [
            ('bob', 'abcdefghijk', 'Morceau', '49', 1, 'C2', 'C4@404', '30.5%:62%', 'song'),
            ('bob', 'lmnopqrstuv', 'Morceau restauré', '61', 0, '', '', '', 'restored'),
        ])
        self.assertTrue((self.root / 'midi' / 'song.mid').is_file())

    def test_regeneration_publishes_to_the_same_entry_only_after_success(self):
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state, midi_path)
                VALUES ('song', 'alice', 'youtube', 'abcdefghijk', 'Étude', '61', 1, 'ready', 'recovered.mid')
            """)
            db.execute("INSERT INTO usage VALUES ('song', 'alice', 4, 1)")
            db.execute("INSERT INTO song_levels VALUES ('song', 'alice', 'easy')")
            db.execute("INSERT INTO practice_loops VALUES ('song', 'alice', 0, 1, 1)")
            db.execute("INSERT INTO hand_choices VALUES ('song', 'alice', 2, 'left')")
        original = self.root / 'midi' / 'recovered.mid'
        midi = mido.MidiFile()
        track = midi.add_track()
        track.append(mido.Message('note_on', note=57))
        track.append(mido.Message('note_off', note=57, time=960))
        midi.save(original)
        notes_url = '/songs/song/notes'
        self.assertEqual([note['pitch'] for note in alice.get(notes_url).get_json()['notes']], [57])

        self.post(bob, '/songs/song/regenerate')
        self.post(alice, '/songs/song/delete')
        self.assertIn('Attends la fin de la reconversion', alice.get('/').text)
        with patch('web.worker.acquire', return_value=(Path('cached.mp4'), 'Étude', 'youtube_cache')), \
                patch('web.worker.run_command', return_value=(1, 'conversion failed')):
            self.assertTrue(process_one(self.root))
        self.assertEqual(bob.get('/jobs').get_json()[0]['state'], 'failed')
        with self.post(bob, '/songs/song/file', share='1') as downloaded:
            self.assertEqual(downloaded.data, original.read_bytes())
        self.assertEqual([note['pitch'] for note in alice.get(notes_url).get_json()['notes']], [57])

        self.post(bob, '/convert', url='https://youtu.be/abcdefghijk', redo='1', keys='49')

        def regenerate(command, timeout, *, progress):
            folder = Path(command[command.index('-o') + 1])
            midi = mido.MidiFile()
            track = midi.add_track()
            track.append(mido.Message('note_on', note=60))
            track.append(mido.Message('note_off', note=60, time=960))
            midi.save(folder / 'new.mid')
            report = Path(command[command.index('--verification-report') + 1])
            report.write_text('{"visual_merged": 1, "audio_state": "no_audio"}', encoding='utf-8')
            return 0, ''

        with patch('web.worker.acquire', return_value=(Path('cached.mp4'), 'Étude', 'youtube_cache')), \
                patch('web.worker.run_command', side_effect=regenerate):
            self.assertTrue(process_one(self.root))
        with database(self.root) as db:
            song = db.execute("SELECT id, owner, keys, midi_path FROM jobs WHERE id='song'").fetchone()
            self.assertEqual(tuple(song)[:3], ('song', 'alice', '49'))
            self.assertEqual(tuple(db.execute("SELECT opens, favorite FROM usage WHERE job_id='song'").fetchone()), (4, 1))
            self.assertEqual(db.execute("SELECT midi_path FROM jobs WHERE replaces='song' AND state='ready'").fetchone()[0],
                             'recovered.mid')
        self.assertTrue(original.is_file())
        with self.post(alice, '/songs/song/file', share='1') as downloaded:
            self.assertEqual(downloaded.status_code, 200)
            self.assertEqual(downloaded.data, (self.root / 'midi' / song['midi_path']).read_bytes())
        response = alice.get(notes_url)
        self.assertIn('no-store', response.headers['Cache-Control'])
        roll = response.get_json()
        self.assertEqual(roll['loop'], {'start': 0, 'end': 1, 'enabled': True})
        self.assertEqual([note['pitch'] for note in roll['notes']], [60])
        revision = Path(song['midi_path']).stem[:8]
        self.assertEqual(roll['revision'], revision)
        jobs = bob.get('/jobs', headers={'Accept': 'text/html'}).text
        self.assertIn('href="/songs/song/practice"', jobs)
        self.assertIn(f'MIDI remplacé · version {revision}', jobs)
        with redirect_stdout(StringIO()):
            rebuild_library(self.root)
        library = alice.get('/').text
        self.assertEqual(library.count('data-download-form'), 1)
        self.assertIn('data-level="easy"', library)
        self.assertIn('data-opens="4"', library)
        self.assertIn(f'Version MIDI {revision}', library)
        self.assertIn('aucune bande-son exploitable', library)

    def test_regeneration_can_use_a_local_source_and_then_redownload(self):
        alice = self.sign_in('alice')
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES ('song', 'alice', 'youtube', 'abcdefghijk', 'Étude', '61', 1, 'ready')
            """)
            db.execute('INSERT INTO youtube_schedule VALUES (1, ?)', (int(time.time()) + 600,))
        mido.MidiFile().save(self.root / 'midi' / 'song.mid')
        endpoint = '/songs/song/regenerate'
        page = alice.get('/').text
        self.assertIn('Refaire avec un fichier vidéo', page)
        self.assertEqual(self.post(alice, endpoint, replace_video='1',
                                   video=(BytesIO(b'video with sound'), 'higher resolution.mp4')).status_code, 303)
        self.assertEqual(alice.get('/jobs').get_json()[0]['steps'][0]['label'], 'Envoi du fichier')
        sources = []

        def regenerate(command, timeout, *, progress):
            source = Path(command[2])
            self.assertEqual(source.read_bytes(), b'video with sound')
            sources.append(source)
            output = Path(command[command.index('-o') + 1])
            mido.MidiFile().save(output / 'new.mid')
            report = Path(command[command.index('--verification-report') + 1])
            report.write_text('{"video_width": 1280, "video_height": 720, "video_fps": 30}', encoding='utf-8')
            return 0, ''

        with patch('web.worker.acquire') as youtube, patch('web.worker.has_audio', return_value=True), \
                patch('web.worker.run_command', side_effect=regenerate):
            self.assertTrue(process_one(self.root))
            youtube.assert_not_called()
        self.assertEqual(len(sources), 1)
        self.assertTrue(sources[0].is_file())
        with database(self.root) as db:
            song = db.execute("SELECT kind, source, title, video_path FROM jobs WHERE id='song'").fetchone()
        self.assertEqual(tuple(song)[:3], ('youtube', 'abcdefghijk', 'Étude'))
        self.assertEqual(self.root / 'uploads' / song['video_path'], sources[0])
        self.assertIn('Vidéo envoyée ·', alice.get('/').text)
        self.assertIn('1280 × 720 · 30 images/s', alice.get('/').text)
        self.assertIn('Avec son', alice.get('/').text)
        self.assertEqual(self.post(alice, endpoint).status_code, 303)
        with database(self.root) as db:
            queued = db.execute("SELECT video_path, refresh_video FROM jobs WHERE state='queued'").fetchone()
            self.assertEqual(tuple(queued), (None, 1))
            db.execute('DELETE FROM youtube_schedule')
        with patch('web.worker.acquire', side_effect=ConversionError('Test failed redownload')) as youtube:
            self.assertTrue(process_one(self.root))
            self.assertTrue(youtube.call_args.kwargs['refresh'])
        self.assertIn('Vidéo envoyée ·', alice.get('/').text)

    def test_delete_removes_only_the_selected_duplicate_for_everyone(self):
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES ('older', 'alice', 'youtube', 'abcdefghijk', 'Étude', '61', 0, 'ready'),
                       ('newer', 'alice', 'youtube', 'abcdefghijk', 'Étude', '61', 0, 'ready')
            """)
        for job_id in ('older', 'newer'):
            mido.MidiFile().save(self.root / 'midi' / f'{job_id}.mid')
        endpoint = '/songs/older/delete'
        self.assertIn(f'action="{endpoint}"', alice.get('/').text)
        self.assertEqual(self.app.test_client().post(endpoint).status_code, 302)
        self.assertEqual(alice.post(endpoint).status_code, 400)
        self.assertEqual(self.post(alice, endpoint).status_code, 303)
        self.assertIn('Morceau supprimé de la bibliothèque.', alice.get('/').text)
        self.assertEqual(bob.get('/songs/older/practice').status_code, 404)
        self.assertEqual(bob.get('/songs/newer/practice').status_code, 200)
        self.assertTrue((self.root / 'midi' / 'older.mid').is_file())
        with redirect_stdout(StringIO()):
            rebuild_library(self.root)
        library = bob.get('/').text
        self.assertEqual(library.count('data-download-form'), 1)
        self.assertIn('id="song-newer"', library)
        self.assertEqual([job['id'] for job in alice.get('/jobs').get_json()], ['newer'])
        self.post(bob, '/convert', url='https://youtu.be/abcdefghijk')
        self.assertIn('Ce MIDI est déjà dans la bibliothèque.', bob.get('/convert').text)

    def test_rebuild_uses_existing_files_and_skips_identical_and_indexed_midis(self):
        alphabet = self.root / 'midi'
        original = alphabet / 'already-indexed.mid'
        mido.MidiFile().save(original)
        (alphabet / 'duplicate.mid').write_bytes(original.read_bytes())
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES ('already-indexed', 'alice', 'youtube', 'abcdefghijk', 'Titre enregistré', '61', 0, 'ready')
            """)
        nested = alphabet / 'Récupération'
        nested.mkdir()
        recovered = nested / 'Étude.midi'
        midi = mido.MidiFile()
        midi.add_track('Étude').append(mido.Message('note_on', note=60))
        midi.save(recovered)
        before = recovered.read_bytes()
        (alphabet / 'not-a-midi.mid').write_bytes(b'bad data')
        with redirect_stdout(StringIO()):
            rebuild_library(self.root)
            rebuild_library(self.root)
        with database(self.root) as db:
            jobs = db.execute('SELECT id, owner, title, midi_path FROM jobs ORDER BY rowid').fetchall()
        self.assertEqual(tuple(jobs[0]), ('already-indexed', 'alice', 'Titre enregistré', None))
        self.assertEqual(len(jobs), 2)
        song_id, owner, title, relative = jobs[1]
        self.assertEqual((owner, title, relative), ('import', 'Étude', 'Récupération/Étude.midi'))
        self.assertEqual(recovered.read_bytes(), before)
        self.assertEqual(len(list(alphabet.rglob('*.mid'))), 3)
        alice = self.sign_in('alice')
        self.assertIn('Étude', alice.get('/').text)
        with self.post(alice, f'/songs/{song_id}/file') as downloaded:
            self.assertEqual(downloaded.status_code, 200)
            self.assertEqual(downloaded.data, before)

    def test_backup_copies_committed_wal_data_and_keeps_daily_and_monthly_snapshots(self):
        from sqlite3 import connect

        today = date(2026, 12, 22)
        folder = self.root / 'backups'
        folder.mkdir()
        for day in ('2026-12-20', '2026-12-15', '2026-11-25', '2026-11-03', '2026-10-24',
                    '2026-09-10', '2026-08-03', '2026-07-14', '2026-06-30'):
            (folder / f'library-{day}.sqlite3').touch()
        (folder / 'manual.sqlite3').touch()
        with closing(connect(self.root / 'library.sqlite3')) as live:
            live.execute("INSERT INTO auth_settings(name, value) VALUES ('test', 'avant')")
            live.commit()
            snapshot = backup_library(self.root, today=today)
            live.execute("UPDATE auth_settings SET value='après' WHERE name='test'")
            live.commit()
            self.assertIsNone(backup_library(self.root, today=today))
        with closing(connect(snapshot.as_uri() + '?mode=ro', uri=True)) as saved:
            self.assertEqual(saved.execute("SELECT value FROM auth_settings WHERE name='test'").fetchone()[0], 'avant')
            self.assertEqual(saved.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(sorted(path.name for path in folder.glob('*.sqlite3')), [
            'library-2026-07-14.sqlite3', 'library-2026-08-03.sqlite3', 'library-2026-09-10.sqlite3',
            'library-2026-10-24.sqlite3', 'library-2026-11-25.sqlite3', 'library-2026-12-20.sqlite3',
            'library-2026-12-22.sqlite3', 'manual.sqlite3',
        ])

    def test_song_metadata_restores_display_title_and_youtube_duplicate_detection(self):
        stored = self.root / 'midi' / '8be867b636214245a464281a91d63721.mid'
        mido.MidiFile().save(stored)
        title = 'Étude depuis YouTube'
        with database(self.root) as db:
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES (?, 'alice', 'youtube', 'abcdefghijk', ?, '61', 0, 'ready')
            """, (stored.stem, title))
        backfill_song_metadata(self.root)
        sidecar = song_metadata_path(stored)
        self.assertEqual(json.loads(sidecar.read_text(encoding='utf-8')), {
            'title': title,
            'youtube_url': 'https://www.youtube.com/watch?v=abcdefghijk',
        })

        recovered = self.root / 'recovered'
        midi_dir = recovered / 'midi'
        midi_dir.mkdir(parents=True)
        shutil.copyfile(stored, midi_dir / 'a-copy-without-metadata.mid')
        shutil.copyfile(stored, midi_dir / stored.name)
        shutil.copyfile(sidecar, midi_dir / sidecar.name)
        with redirect_stdout(StringIO()):
            rebuild_library(recovered)
        with database(recovered) as db:
            jobs = [tuple(row) for row in db.execute('SELECT owner, kind, source, title, midi_path FROM jobs')]
        self.assertEqual(jobs, [('import', 'youtube', 'abcdefghijk', title, stored.name)])

        self.app = create_app(recovered, {'session_key': 'x' * 64, 'users': {
            'alice': generate_password_hash('phrase de test familiale'),
        }})
        alice = self.sign_in('alice')
        self.assertIn(title, alice.get('/').text)
        self.post(alice, '/convert', url='https://youtu.be/abcdefghijk')
        self.assertIn('Ce MIDI est déjà dans la bibliothèque.', alice.get('/convert').text)
        self.assertFalse(process_one(recovered))

    def test_youtube_retry_and_cooldown_survive_between_worker_runs(self):
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        first_id = 'abcdefghijk'
        second_id = 'lmnopqrstuv'
        self.post(alice, '/convert', url=f'https://youtu.be/{first_id}\nhttps://youtu.be/{second_id}')
        self.post(bob, '/convert', url='https://youtu.be/oAIVepVfshM')
        attempts = []
        initial = int(time.time())

        def commands(command, timeout, *, progress):
            if 'yt_dlp' in command:
                video_id = command[-1].split('=')[-1]
                attempts.append(video_id)
                if len(attempts) <= 2:
                    return 1, 'ERROR: HTTP Error 403: Forbidden'
                dest = Path(command[command.index('--output') + 1]).parent
                (dest / 'video.mp4').write_bytes(b'test video')
                (dest / 'video.info.json').write_text(json.dumps({'title': video_id}))
            else:
                dest = Path(command[command.index('-o') + 1])
                mido.MidiFile().save(dest / 'output.mid')
            return 0, ''

        with patch('web.worker.run_command', side_effect=commands), patch('web.worker.time.time', return_value=initial) as clock:
            self.assertTrue(process_one(self.root))
            first, second = alice.get('/jobs').get_json()
            self.assertEqual(first['wait']['remaining'], 300)
            self.assertIn('HTTP 403 · tentative 2', first['wait']['text'])
            self.assertEqual(second['wait']['remaining'], 300)
            self.assertEqual(bob.get('/jobs').get_json()[0]['wait']['remaining'], 300)
            self.assertIn('HTTP 403 · attempt 2', alice.get('/jobs', headers={
                'Accept': 'text/html', 'Accept-Language': 'en',
            }).text)
            self.assertFalse(process_one(self.root))

            self.post(alice, '/convert', video=(BytesIO(b'test local upload'), 'local.mp4'))
            self.assertTrue(process_one(self.root))
            self.assertEqual(attempts, [first_id])

            clock.return_value = initial + 300
            initialize(self.root)
            self.assertTrue(process_one(self.root))
            first = alice.get('/jobs').get_json()[0]
            self.assertEqual(first['wait']['remaining'], 600)
            self.assertIn('HTTP 403 · tentative 3', first['wait']['text'])
            clock.return_value = initial + 899
            self.assertFalse(process_one(self.root))

            clock.return_value = initial + 900
            self.assertTrue(process_one(self.root))
            jobs = alice.get('/jobs').get_json()
            self.assertEqual(next(job for job in jobs if job['title'] == first_id)['state'], 'ready')
            self.assertEqual(jobs[0]['wait']['remaining'], 120)
            self.assertIn('File YouTube en pause', jobs[0]['wait']['text'])
            clock.return_value = initial + 1019
            self.assertFalse(process_one(self.root))
            clock.return_value = initial + 1020
            self.assertTrue(process_one(self.root))
            self.assertEqual(attempts, [first_id, first_id, first_id, second_id])

    def test_youtube_non_403_failure_is_reported_without_retries(self):
        alice = self.sign_in('alice')
        self.post(alice, '/convert', url='https://youtu.be/oAIVepVfshM')
        report = 'ERROR: unable to download video data: HTTP Error 429: Too Many Requests'
        log = StringIO()

        def reject(command, timeout, *, progress):
            progress('progress|download|5242880|10485760')
            active = alice.get('/jobs').get_json()[0]
            self.assertEqual([step['status'] for step in active['steps']], ['active', 'pending', 'pending'])
            self.assertEqual(active['progress']['text'], '50 % · 5,0 Mio reçus')
            fragment = alice.get('/jobs', headers={'Accept': 'text/html'}).get_data(as_text=True)
            self.assertIn('Ajout à la bibliothèque', fragment)
            self.assertIn('<progress', fragment)
            return 1, report

        with patch('web.worker.run_command', side_effect=reject) as run, redirect_stderr(log):
            self.assertTrue(process_one(self.root))
            self.assertFalse(process_one(self.root))
        run.assert_called_once()
        self.assertIn('oAIVepVfshM', log.getvalue())
        self.assertIn(report, log.getvalue())
        failed = alice.get('/jobs').get_json()[0]
        self.assertIn('HTTP 429', failed['error'])
        self.assertEqual([step['status'] for step in failed['steps']], ['failed', 'pending', 'pending'])

    def test_progress_with_unknown_total(self):
        alice = self.sign_in('alice')
        self.post(alice, '/convert', url='https://youtu.be/abcdefghijk')
        with database(self.root) as db:
            db.execute("UPDATE jobs SET state='converting', progress=?",
                       (json.dumps({'phase': 'read', 'current': 2400, 'total': None}),))
        job = alice.get('/jobs').get_json()[0]
        self.assertEqual([step['status'] for step in job['steps']], ['done', 'active', 'pending'])
        self.assertEqual(job['progress']['text'], '2\u202f400 images traitées')
        self.assertNotIn('<progress', alice.get('/jobs', headers={'Accept': 'text/html'}).get_data(as_text=True))

    def test_existing_database_gains_progress_fields(self):
        legacy = self.root / 'legacy'
        legacy.mkdir()
        with database(legacy) as db:
            db.executescript(SCHEMA.replace('    progress TEXT,\n    failed_stage TEXT,\n', '')
                             .replace('    youtube_retries INTEGER NOT NULL DEFAULT 0,\n', '')
                             .replace('    midi_path TEXT,\n', '')
                             .replace('    video_path TEXT,\n', '')
                             .replace('    refresh_video INTEGER NOT NULL DEFAULT 0,\n', '')
                             .replace('    replaces TEXT REFERENCES jobs(id),\n', '')
                             .replace('    expires_at INTEGER NOT NULL,\n    fetched INTEGER NOT NULL DEFAULT 0',
                                      '    expires_at INTEGER NOT NULL')
                             .replace("    keyboard_band TEXT NOT NULL DEFAULT '',\n", ''))
            db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES ('song', 'alice', 'youtube', 'abcdefghijk', 'Ancien MIDI', '61', 0, 'ready'),
                       ('redo', 'alice', 'youtube', 'abcdefghijk', 'Nouvelle version', '61', 0, 'queued')
            """)
        initialize(legacy)
        initialize(legacy)
        with database(legacy) as db:
            song = db.execute("""
                SELECT title, state, progress, failed_stage, keyboard_band, youtube_retries, midi_path, video_path FROM jobs
                WHERE id='song'
            """).fetchone()
            self.assertIn('fetched', {column['name'] for column in db.execute('PRAGMA table_info(midiano_links)')})
            self.assertEqual(db.execute("SELECT replaces FROM jobs WHERE id='redo'").fetchone()[0], 'song')
            self.assertEqual(db.execute("SELECT refresh_video FROM jobs WHERE id='redo'").fetchone()[0], 0)
        self.assertEqual(tuple(song), ('Ancien MIDI', 'ready', None, None, '', 0, None, None))

    def test_youtube_failure_categories(self):
        cases = (
            ("ERROR: Sign in to confirm you're not a bot", 'vérification'),
            ('ERROR: HTTP Error 429: Too Many Requests', 'HTTP 429'),
            ('ERROR: Requested format is not available', 'aucun flux vidéo'),
            ('[download] File is larger than max-filesize', '512 Mio'),
        )
        for output, category in cases:
            with self.subTest(category=category):
                self.assertIn(category, str(youtube_failure(output, 1)[0]))
        report = 'ERROR: failed to fetch https://example.test/media?token=sensitive'
        error, detail = youtube_failure(report, 1)
        self.assertIn('failed to fetch', str(error))
        self.assertNotIn('sensitive', str(error) + detail)


if __name__ == '__main__':
    unittest.main()
