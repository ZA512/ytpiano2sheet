"""Manage local family accounts and add existing MIDI files to the library."""

import argparse
from getpass import getpass
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from werkzeug.security import generate_password_hash

from web.accounts import MAX_PASSWORD_LENGTH, USERNAME_PATTERN, minimum_password_length
from web.song_metadata import read_song_metadata, song_metadata_path, write_song_metadata
from web.storage import data_directory, database, initialize, midi_file, safe_title

MIDI_EXTENSIONS = {'.mid', '.midi'}


def add_user(username, *, env_file=None):
    if not USERNAME_PATTERN.fullmatch(username):
        raise SystemExit('Utilise un identifiant de 1 à 40 lettres, chiffres, points ou tirets.')
    settings = {}
    if env_file is None:
        path = Path(os.environ.get('YTPIANO2SHEET_USERS', 'config/users.json'))
        raw = path.read_text(encoding='utf-8') if path.exists() else None
    else:
        from dotenv import dotenv_values

        path = env_file
        settings = dotenv_values(path, interpolate=False) if path.exists() else {}
        raw = settings.get('YTPIANO2SHEET_AUTH_JSON')
    try:
        minimum = minimum_password_length({**os.environ, **settings})
    except ValueError as err:
        raise SystemExit(str(err)) from None
    config = json.loads(raw) if raw else {'session_key': secrets.token_hex(32), 'users': {}}
    password = getpass('Mot de passe : ')
    if len(password) < minimum:
        unit = 'caractère' if minimum == 1 else 'caractères'
        raise SystemExit(f'Choisis au moins {minimum} {unit}.')
    if len(password) > MAX_PASSWORD_LENGTH:
        raise SystemExit(f'Choisis au plus {MAX_PASSWORD_LENGTH} caractères.')
    if password != getpass('Confirmation : '):
        raise SystemExit('Les mots de passe diffèrent.')
    config['users'][username] = generate_password_hash(password)
    path.parent.mkdir(parents=True, exist_ok=True)
    if env_file is None:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            json.dump(config, handle, indent=2, ensure_ascii=False)
            handle.write('\n')
        temp.replace(path)
    else:
        from dotenv import set_key

        path.touch(mode=0o600, exist_ok=True)
        path.chmod(0o600)
        set_key(path, 'YTPIANO2SHEET_AUTH_JSON', json.dumps(config, separators=(',', ':')), quote_mode='always')
    print(f'Compte {username} enregistré dans {path}.')


def read_midi(path):
    from mido import MidiFile

    try:
        data = path.read_bytes()
        MidiFile(file=BytesIO(data))
        return data
    except (ValueError, EOFError, OSError) as err:
        print(f'Ignoré : {path.name} ({err})')
        return None


def import_midis(directory, owner):
    root = data_directory()
    initialize(root)
    if not directory.is_dir():
        raise SystemExit(f'Dossier introuvable : {directory}')
    count = 0
    for path in sorted(directory.rglob('*')):
        if path.suffix.lower() not in MIDI_EXTENSIONS or not path.is_file():
            continue
        data = read_midi(path)
        if data is None:
            continue
        source = hashlib.sha256(data).hexdigest()
        job_id = uuid4().hex
        title = safe_title(path.stem)
        with database(root) as db:
            cursor = db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES (?, ?, 'import', ?, ?, '', 0, 'ready') ON CONFLICT DO NOTHING
            """, (job_id, owner, source, title))
            if cursor.rowcount:
                target = root / 'midi' / f'{job_id}.mid'
                write_song_metadata(target, title)
                target.write_bytes(data)
                count += 1
    print(f'{count} MIDI ajoutés.')


def rebuild_library(root):
    initialize(root)
    folder = root / 'midi'
    added = reconnected = 0
    with database(root) as db:
        db.execute('BEGIN IMMEDIATE')
        paths = set()
        digests = set()
        missing_imports = {}
        for song in db.execute('SELECT id, kind, source, state, midi_path FROM jobs'):
            path = midi_file(root, song)
            paths.add(path)
            if song['state'] != 'ready':
                continue
            if path.is_file():
                with path.open('rb') as handle:
                    digests.add(hashlib.file_digest(handle, 'sha256').hexdigest())
            elif song['kind'] == 'import':
                missing_imports[song['source']] = song['id']

        unindexed = (path for path in folder.rglob('*') if path.suffix.lower() in MIDI_EXTENSIONS
                     and path not in paths and not path.is_symlink() and path.is_file())
        # Prefer the copy with metadata when recovering identical files.
        for path in sorted(unindexed, key=lambda path: (not song_metadata_path(path).is_file(), path)):
            data = read_midi(path)
            if data is None:
                continue
            digest = hashlib.sha256(data).hexdigest()
            if digest in digests:
                continue
            title, video_id = read_song_metadata(path)
            relative = path.relative_to(folder).as_posix()
            kind = 'youtube' if video_id else 'import'
            source = video_id or digest
            existing_id = missing_imports.pop(digest, None)
            if existing_id:
                db.execute('UPDATE jobs SET midi_path=?, kind=?, source=? WHERE id=?',
                           (relative, kind, source, existing_id))
                reconnected += 1
            else:
                db.execute("""
                    INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state, midi_path)
                    VALUES (?, 'import', ?, ?, ?, '', 0, 'ready', ?)
                """, (uuid4().hex, kind, source, title, relative))
                added += 1
            digests.add(digest)
    print(f'{added} MIDI ajoutés, {reconnected} fichiers rattachés à une entrée existante.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    user = commands.add_parser('user', help='créer ou mettre à jour un compte')
    user.add_argument('username')
    user.add_argument('--env-file', type=Path, help='enregistrer les comptes dans ce fichier .env pour Compose')
    library = commands.add_parser('import', help='ajouter les fichiers .mid et .midi d’un dossier')
    library.add_argument('directory', type=Path)
    library.add_argument('--owner', default='Import')
    commands.add_parser('rebuild-library', help='réindexer les MIDI déjà présents dans le dossier de données')
    args = parser.parse_args()
    if args.command == 'user':
        add_user(args.username, env_file=args.env_file)
    elif args.command == 'rebuild-library':
        rebuild_library(data_directory())
    else:
        import_midis(args.directory, args.owner)


if __name__ == '__main__':
    main()
