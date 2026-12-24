"""Conservative title hints for the personal difficulty filter."""

import re
import unicodedata

LEVELS = {
    'easy': 'Facile',
    'intermediate': 'Intermédiaire',
    'advanced': 'Avancé',
}
KEYWORDS = {
    'easy': 'easy|beginner|beginners|facile|debutant|debutants',
    'intermediate': 'intermediate|medium|intermediaire|moyen',
    'advanced': 'advanced|difficult|expert|avance|difficile|hard',
}


def title_level(title):
    normalized = ''.join(c for c in unicodedata.normalize('NFKD', title.casefold())
                         if not unicodedata.combining(c))
    tags = re.findall(r'\(([^()]*)\)|\[([^\[\]]*)\]', normalized)
    tagged = ' '.join(left or right for left, right in tags)
    tagged += ' ' + ' '.join(re.split(r'\s+[-–—|]\s+|:\s+', normalized)[1:])
    context = r'(?:niveau|level|version|tutorial|tutoriel|piano|arrangement)'
    levels = [level for level, words in KEYWORDS.items()
              if re.search(rf'\b(?:{words})\b', tagged) or re.search(
                  rf'\b(?:(?:{words})\s+{context}|{context}\s+(?:{words}))\b', normalized)]
    return levels[0] if len(levels) == 1 else ''
