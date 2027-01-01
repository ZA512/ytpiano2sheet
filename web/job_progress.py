"""Progress shared by the conversion worker and the job status page."""

import json

from web.i18n import translate, translate_job_message

STAGES = ('downloading', 'converting', 'publishing')
PHASES = {
    'download': ('Réception de la vidéo', 'bytes'),
    'sample': ('Échantillonnage de la vidéo', 'images'),
    'keyboard': ('Calibration du clavier', None),
    'speed': ('Mesure du défilement', 'images'),
    'read': ('Lecture de la vidéo', 'images'),
    'align': ('Alignement des touches', None),
    'detect': ('Détection des barres', None),
    'match': ('Association des barres aux touches', 'images'),
    'notes': ('Assemblage des notes', 'touches'),
    'verify': ('Vérification des attaques', None),
    'audio': ('Vérification avec la bande-son', None),
    'colors': ('Regroupement par couleur', None),
    'write': ('Écriture du MIDI', None),
}


def parse_progress(line):
    fields = line.split('|')
    if len(fields) != 4 or fields[0] != 'progress' or fields[1] not in PHASES:
        return None
    phase = fields[1]
    current, total = (int(value) if value.isascii() and value.isdecimal() else None for value in fields[2:])
    if not total or (current is not None and current > total):
        total = None
    return {'phase': phase, 'current': current, 'total': total}


def describe_progress(progress, language):
    label, unit = PHASES[progress['phase']]
    current, total = progress['current'], progress['total']
    if current is None or unit is None:
        text = None
    elif unit == 'bytes':
        size = f'{current / 1024**2:.1f}'
        if language == 'fr':
            size = size.replace('.', ',')
        text = translate('{size} Mio reçus', language, size=size)
    else:
        count = f'{current:,} / {total:,}' if total else f'{current:,}'
        if language == 'fr':
            count = count.replace(',', '\u202f')
        message = '{count} ' + unit + ('' if total else ' traitées')
        text = translate(message, language, count=count)
    if text is not None and total:
        text = translate('{percent} % · {text}', language, percent=100 * current // total, text=text)
    return {**progress, 'label': translate(label, language), 'text': text}


def youtube_wait(job, language, now):
    available_at = job.pop('youtube_available_at')
    if job['kind'] != 'youtube' or job['state'] != 'queued' or available_at is None:
        return None
    retrying = bool(job['youtube_retries'] and job['error'])
    remaining = max(0, available_at - now)
    if not remaining and not retrying:
        return None
    minutes, seconds = divmod(remaining, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        delay = f'{hours} h {minutes:02} min'
    elif minutes:
        delay = f'{minutes} min {seconds:02} s'
    else:
        delay = f'{seconds} s'
    message = ('HTTP 403 · tentative {attempt} dans {delay}' if retrying
               else 'File YouTube en pause · reprise dans {delay}')
    return {
        'retrying': retrying, 'until': available_at, 'remaining': remaining,
        'text': translate(message, language, delay=delay, attempt=job['youtube_retries'] + 1),
    }


def job_view(row, language, *, now):
    job = dict(row)
    source = job.pop('source')
    if job['kind'] == 'youtube' and job['title'] == f'Vidéo YouTube · {source}':
        job['title'] = translate('Vidéo YouTube · {source}', language, source=source)
    for field in ('error', 'warning'):
        job[field] = translate_job_message(job[field], language)
    wait = youtube_wait(job, language, now)
    state = job['state']
    failed_stage = job.pop('failed_stage')
    stage = failed_stage if state == 'failed' else state
    at = STAGES.index(stage) if stage in STAGES else -1
    labels = ('Envoi du fichier' if job['kind'] == 'upload' else 'Téléchargement',
              'Conversion', 'Ajout à la bibliothèque')
    steps = []
    for index, label in enumerate(labels):
        if state == 'ready' or index < at or (index == 0 and job['kind'] == 'upload'):
            status, text = 'done', 'OK'
        elif index == at and state == 'failed':
            status, text = 'failed', 'Échec'
        elif index == at:
            status, text = 'active', 'En cours'
        elif state == 'failed' and at == -1:
            status, text = 'unknown', 'Non renseigné'
        elif index == 0 and wait:
            status, text = 'pending', 'En pause'
        else:
            status, text = 'pending', 'En attente'
        steps.append({'label': translate(label, language), 'status': status, 'text': translate(text, language)})
    raw = job.pop('progress')
    progress = describe_progress(json.loads(raw), language) if raw and state in STAGES else None
    return {**job, 'steps': steps, 'progress': progress, 'wait': wait}
