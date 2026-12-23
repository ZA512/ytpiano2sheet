"""Inputs accepted by the family web interface."""

import re
from urllib.parse import parse_qs, urlsplit

VIDEO_EXTENSIONS = {'.mp4', '.webm', '.mkv', '.mov', '.m4v', '.avi'}
YOUTUBE_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'}
MAX_YOUTUBE_LINKS = 100


class YouTubeListError(ValueError):
    def __init__(self, message, **values):
        super().__init__(message)
        self.values = values


def youtube_watch_url(video_id):
    return f'https://www.youtube.com/watch?v={video_id}'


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


def youtube_ids(text):
    """Validate a whole submission before enqueuing the distinct videos in order."""
    links = [(number, line.strip()) for number, line in enumerate(text.splitlines(), start=1) if line.strip()]
    if len(links) > MAX_YOUTUBE_LINKS:
        raise YouTubeListError('Tu peux ajouter au maximum {limit} liens YouTube à la fois.', limit=MAX_YOUTUBE_LINKS)
    ids = []
    for number, link in links:
        try:
            ids.append(youtube_id(link))
        except ValueError as err:
            if len(links) == 1:
                raise
            raise YouTubeListError('Le lien YouTube à la ligne {line} est invalide.', line=number) from err
    return list(dict.fromkeys(ids))
