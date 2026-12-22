"""Inputs accepted by the family web interface."""

import re
from urllib.parse import parse_qs, urlsplit

VIDEO_EXTENSIONS = {'.mp4', '.webm', '.mkv', '.mov', '.m4v', '.avi'}
YOUTUBE_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'}


def youtube_id(source):
    try:
        url = urlsplit(source.strip())
        if url.scheme not in ('http', 'https') or url.netloc not in YOUTUBE_HOSTS | {'youtu.be'}:
            raise ValueError
        parts = url.path.strip('/').split('/')
        if url.netloc == 'youtu.be' and len(parts) == 1:
            candidate = parts[0]
        elif parts == ['watch']:
            candidate = parse_qs(url.query).get('v', [''])[0]
        elif len(parts) == 2 and parts[0] in ('shorts', 'live', 'embed'):
            candidate = parts[1]
        else:
            raise ValueError
        if re.fullmatch(r'[A-Za-z0-9_-]{11}', candidate):
            return candidate
    except ValueError:
        pass
    raise ValueError('Colle un lien vers une vidéo YouTube.')
