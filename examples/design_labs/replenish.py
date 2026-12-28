"""One store, one SKU per request. The SQLite row is a draft, not a purchase."""
from contextlib import closing
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path


def draft(db, request, proposed, approved):
    if type(proposed) is not int or not 1 <= proposed <= 50:
        return 'reject'
    if approved != (request, proposed):
        return 'review'
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute('CREATE TABLE IF NOT EXISTS drafts '
                     '(request TEXT PRIMARY KEY NOT NULL, units INTEGER NOT NULL)')
        result = conn.execute('INSERT INTO drafts VALUES (?, ?) '
                              'ON CONFLICT(request) DO NOTHING', (request, proposed))
        if result.rowcount == 1:
            return 'created'
        saved, = conn.execute('SELECT units FROM drafts WHERE request = ?',
                              (request,)).fetchone()
        return 'replayed' if saved == proposed else 'conflict'


if __name__ == '__main__':
    with TemporaryDirectory() as folder:
        db = Path(folder) / 'orders.db'
        approval = ('store7:tea:42', 12)
        for units in (12, 12, 20):
            print(draft(db, 'store7:tea:42', units, approval))
