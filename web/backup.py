"""Online SQLite snapshots and rolling retention for the family library."""

from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
import sqlite3
import tempfile

from web.storage import database


def prune_backups(folder, today):
    month = today.year * 12 + today.month
    kept_months = set()
    daily_cutoff = today - timedelta(days=6)
    for path in sorted(folder.glob('library-????-??-??.sqlite3'), reverse=True):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            day = date.fromisoformat(path.stem.removeprefix('library-'))
        except ValueError:
            continue
        if day > today:
            continue
        snapshot_month = day.year * 12 + day.month
        if day >= daily_cutoff or (month - snapshot_month < 6 and snapshot_month not in kept_months):
            kept_months.add(snapshot_month)
        else:
            path.unlink()


def backup_library(root, *, today=None):
    """Keep the first consistent snapshot of each UTC day."""
    today = today or datetime.now(UTC).date()
    folder = root / 'backups'
    folder.mkdir(mode=0o700, exist_ok=True)
    snapshot = folder / f'library-{today.isoformat()}.sqlite3'
    created = not snapshot.is_file()
    if created:
        with tempfile.NamedTemporaryFile(dir=folder, prefix='.library-', delete=False) as handle:
            temporary = Path(handle.name)
        try:
            with database(root) as source, closing(sqlite3.connect(temporary)) as target:
                source.backup(target)
            temporary.replace(snapshot)
        finally:
            temporary.unlink(missing_ok=True)
    prune_backups(folder, today)
    return snapshot if created else None
