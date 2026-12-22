"""Manage local family accounts and add existing MIDI files to the library."""

import argparse
from getpass import getpass
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
from uuid import uuid4

from werkzeug.security import generate_password_hash

from web.storage import data_directory, database, initialize, safe_title


def add_user(username):
    if not re.fullmatch(r'[\w.-]{1,40}', username):
        raise SystemExit('Utilise un identifiant de 1 à 40 lettres, chiffres, points ou tirets.')
    path = Path(os.environ.get('YTPIANO2SHEET_USERS', 'config/users.json'))
    config = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
        'session_key': secrets.token_hex(32), 'users': {}}
    password = getpass('Mot de passe : ')
    if len(password) < 12:
        raise SystemExit('Choisis au moins 12 caractères.')
    if password != getpass('Confirmation : '):
        raise SystemExit('Les mots de passe diffèrent.')
    config['users'][username] = generate_password_hash(password)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        json.dump(config, handle, indent=2, ensure_ascii=False)
        handle.write('\n')
    temp.replace(path)
    print(f'Compte {username} enregistré dans {path}.')


def import_midis(directory, owner):
    from mido import MidiFile

    root = data_directory()
    initialize(root)
    if not directory.is_dir():
        raise SystemExit(f'Dossier introuvable : {directory}')
    count = 0
    for path in sorted(directory.rglob('*')):
        if path.suffix.lower() not in ('.mid', '.midi') or not path.is_file():
            continue
        data = path.read_bytes()
        source = hashlib.sha256(data).hexdigest()
        try:
            MidiFile(file=BytesIO(data))
        except (ValueError, EOFError, OSError) as err:
            print(f'Ignoré : {path.name} ({err})')
            continue
        job_id = uuid4().hex
        with database(root) as db:
            cursor = db.execute("""
                INSERT INTO jobs(id, owner, kind, source, title, keys, colors, state)
                VALUES (?, ?, 'import', ?, ?, '', 0, 'ready') ON CONFLICT DO NOTHING
            """, (job_id, owner, source, safe_title(path.stem)))
            if cursor.rowcount:
                (root / 'midi' / f'{job_id}.mid').write_bytes(data)
                count += 1
    print(f'{count} MIDI ajoutés.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    user = commands.add_parser('user', help='créer ou mettre à jour un compte')
    user.add_argument('username')
    library = commands.add_parser('import', help='ajouter les fichiers .mid et .midi d’un dossier')
    library.add_argument('directory', type=Path)
    library.add_argument('--owner', default='Import')
    args = parser.parse_args()
    if args.command == 'user':
        add_user(args.username)
    else:
        import_midis(args.directory, args.owner)


if __name__ == '__main__':
    main()
