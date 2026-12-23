"""Package the optional Firefox bridge for the current library address."""

from io import BytesIO
import json
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

EXTENSION_DIR = Path(__file__).resolve().parents[1] / 'firefox-extension'


def firefox_bundle(host):
    address = urlsplit('//' + host)
    if not address.hostname or address.username is not None or address.path or address.query or address.fragment:
        raise ValueError('Adresse de bibliothèque invalide.')
    hostname = address.hostname
    pattern_host = f'[{hostname}]' if ':' in hostname else hostname
    if '*' in pattern_host or '\\' in pattern_host or any(char.isspace() for char in pattern_host):
        raise ValueError('Adresse de bibliothèque invalide.')
    manifest = json.loads((EXTENSION_DIR / 'manifest.json').read_text(encoding='utf-8'))
    library_pattern = f'*://{pattern_host}/*'
    manifest['content_scripts'][0]['matches'] = [library_pattern]
    manifest['host_permissions'].append(library_pattern)
    manifest.pop('optional_host_permissions', None)
    config = 'const configuredLibraryHost = ' + json.dumps(address.netloc.lower()) + ';\n'
    contents = BytesIO()
    with ZipFile(contents, 'w', compression=ZIP_DEFLATED) as bundle:
        bundle.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        bundle.writestr('config.js', config)
        for name in ('background.js', 'library.js', 'player.js'):
            bundle.write(EXTENSION_DIR / name, name)
        bundle.write(EXTENSION_DIR.parent / 'LICENSE', 'LICENSE')
    contents.seek(0)
    return contents
