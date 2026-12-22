"""Family flow against SQLite and the real offline conversion worker."""

from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import mido
import numpy as np
from werkzeug.security import generate_password_hash

from test_ytpiano2sheet import FPS, H, W, frame
from web.app import create_app
from web.source import youtube_id
from web.storage import database
from web.worker import acquire, process_one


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

    def test_upload_and_family_library(self):
        alice = self.sign_in('alice')
        bob = self.sign_in('bob')
        self.assertEqual(alice.post('/convert', data={'url': 'https://youtu.be/abcdefghijk'}).status_code, 400)
        video = self.root / 'synth.mp4'
        writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*'mp4v'), FPS, (W, H))
        self.assertTrue(writer.isOpened())
        rng = np.random.default_rng(42)
        for i in range(10 * FPS):
            writer.write(frame(i, rng, two_colors=True))
        writer.release()
        result = self.post(alice, '/convert', video=(BytesIO(video.read_bytes()), 'Étude familiale.mp4'),
                           keys='61', colors='1')
        self.assertEqual(result.status_code, 303)
        self.assertTrue(process_one(self.root))
        with database(self.root) as db:
            job = db.execute('SELECT * FROM jobs').fetchone()
        self.assertEqual(job['state'], 'ready', job['error'])
        self.assertEqual(job['owner'], 'alice')
        job_id = job['id']
        song = f'/songs/{job_id}'
        page = bob.get('/').get_data(as_text=True)
        self.assertIn('Étude familiale', page)
        self.assertIn('Ajouté par alice', page)
        tracks = json.loads((self.root / 'midi' / f'{job_id}.tracks.json').read_text())
        self.assertEqual(len([track for track in tracks if track['color']]), 2, tracks)
        self.post(alice, f'{song}/hands', **{f"track-{tracks[0]['track']}": 'right'})
        self.post(alice, f'{song}/favorite')
        downloaded = self.post(alice, f'{song}/file')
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

        def download(command, timeout):
            self.assertEqual(command[-1], f'https://www.youtube.com/watch?v={video_id}')
            self.assertIn('--no-playlist', command)
            dest = Path(command[command.index('--output') + 1]).parent
            (dest / 'video.mp4').write_bytes(b'test video')
            (dest / 'video.info.json').write_text('{"title":"Titre original"}')
            return 0, ''

        with patch('web.worker.run_command', side_effect=download) as run:
            video, title = acquire(self.root, video_id)
            self.assertEqual(title, 'Titre original')
            self.assertEqual(acquire(self.root, video_id), (video, title))
            self.assertEqual(run.call_count, 1)
        with database(self.root) as db:
            queued = db.execute("SELECT kind, source, state FROM jobs").fetchone()
        self.assertEqual(tuple(queued), ('youtube', video_id, 'queued'))


if __name__ == '__main__':
    unittest.main()
