"""Progress shared by the conversion worker and the job status page."""

import json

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


def describe_progress(progress):
    label, unit = PHASES[progress['phase']]
    current, total = progress['current'], progress['total']
    if current is None or unit is None:
        text = None
    elif unit == 'bytes':
        text = f'{current / 1024**2:.1f}'.replace('.', ',') + ' Mio reçus'
    else:
        count = f'{current:,} / {total:,}' if total else f'{current:,}'
        text = count.replace(',', '\u202f') + f' {unit}' + ('' if total else ' traitées')
    if text is not None and total:
        text = f'{100 * current // total} % · {text}'
    return {**progress, 'label': label, 'text': text}


def job_view(row):
    job = dict(row)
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
        else:
            status, text = 'pending', 'En attente'
        steps.append({'label': label, 'status': status, 'text': text})
    raw = job.pop('progress')
    progress = describe_progress(json.loads(raw)) if raw and state in STAGES else None
    return {**job, 'steps': steps, 'progress': progress}
