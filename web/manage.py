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

MIN_PASSWORD_LENGTH_SETTING = 'YTPIANO2SHEET_MIN_PASSWORD_LENGTH'
DEFAULT_MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024


def add_user(username, *, env_file=None):
    if not re.fullmatch(r'[\w.-]{1,40}', username):
        raise SystemExit('Utilise un identifiant de 1 à 40 lettres, chiffres, points ou tirets.')
    minimum_value = os.environ.get(MIN_PASSWORD_LENGTH_SETTING, str(DEFAULT_MIN_PASSWORD_LENGTH))
    if env_file is None:
        path = Path(os.environ.get('YTPIANO2SHEET_USERS', 'config/users.json'))
        raw = path.read_text(encoding='utf-8') if path.exists() else None
    else:
        from dotenv import dotenv_values

        path = env_file
        settings = dotenv_values(path, interpolate=False) if path.exists() else {}
        raw = settings.get('YTPIANO2SHEET_AUTH_JSON')
        minimum_value = settings.get(MIN_PASSWORD_LENGTH_SETTING, minimum_value)
    invalid_minimum = f'{MIN_PASSWORD_LENGTH_SETTING} doit être un entier de 1 à {MAX_PASSWORD_LENGTH}.'
    try:
        minimum = int(minimum_value)
    except (TypeError, ValueError):
        raise SystemExit(invalid_minimum) from None
    if not 1 <= minimum <= MAX_PASSWORD_LENGTH:
        raise SystemExit(invalid_minimum)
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
    user.add_argument('--env-file', type=Path, help='enregistrer les comptes dans ce fichier .env pour Compose')
    library = commands.add_parser('import', help='ajouter les fichiers .mid et .midi d’un dossier')
    library.add_argument('directory', type=Path)
    library.add_argument('--owner', default='Import')
    args = parser.parse_args()
    if args.command == 'user':
        add_user(args.username, env_file=args.env_file)
    else:
        import_midis(args.directory, args.owner)


if __name__ == '__main__':
    main()
