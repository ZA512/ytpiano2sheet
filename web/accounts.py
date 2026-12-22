"""Account configuration and password rules shared by web and CLI setup."""

import json
import os
from pathlib import Path
import re
import secrets

from web.storage import database

USERNAME_PATTERN = re.compile(r'[\w.-]{1,40}')
MIN_PASSWORD_LENGTH_SETTING = 'YTPIANO2SHEET_MIN_PASSWORD_LENGTH'
DEFAULT_MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024


def minimum_password_length(settings):
    value = settings.get(MIN_PASSWORD_LENGTH_SETTING, DEFAULT_MIN_PASSWORD_LENGTH)
    error = f'{MIN_PASSWORD_LENGTH_SETTING} doit être un entier de 1 à {MAX_PASSWORD_LENGTH}.'
    try:
        minimum = int(value)
    except (TypeError, ValueError):
        raise ValueError(error) from None
    if not 1 <= minimum <= MAX_PASSWORD_LENGTH:
        raise ValueError(error)
    return minimum


def auth_configuration(credentials):
    logins = {name.strip() for name in os.environ.get('YTPIANO2SHEET_LOGINS', '').split(',') if name.strip()}
    if any(not USERNAME_PATTERN.fullmatch(name) for name in logins):
        raise ValueError('YTPIANO2SHEET_LOGINS doit contenir des identifiants valides séparés par des virgules.')
    if credentials is None:
        raw = os.environ.get('YTPIANO2SHEET_AUTH_JSON')
        path = Path(os.environ.get('YTPIANO2SHEET_USERS', 'config/users.json'))
        if not raw and path.is_file():
            raw = path.read_text(encoding='utf-8')
        credentials = json.loads(raw) if raw else {'users': {}, 'session_key': None}
    users = credentials['users']
    if any(not isinstance(value, str) or not value.startswith('scrypt:') for value in users.values()):
        raise ValueError('Les comptes existants doivent contenir des mots de passe hachés.')
    if not users and not logins:
        raise ValueError('Définis au moins un identifiant dans YTPIANO2SHEET_LOGINS ou avec web.manage user.')
    key = credentials['session_key']
    if (users or key is not None) and (not isinstance(key, str) or len(key) < 32):
        raise ValueError('La clé de session doit contenir au moins 32 caractères.')
    return users, logins, key


def stored_session_key(root):
    with database(root) as db:
        db.execute("""INSERT INTO auth_settings(name, value) VALUES ('session_key', ?)
                      ON CONFLICT(name) DO NOTHING""", (secrets.token_hex(32),))
        return db.execute("SELECT value FROM auth_settings WHERE name='session_key'").fetchone()['value']
