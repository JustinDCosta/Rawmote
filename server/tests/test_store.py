"""The database."""

import sqlite3

from rawmote.store import ADDED, Store


def test_a_database_from_an_earlier_version_gets_what_it_lacks(tmp_path):
    path = tmp_path / "rawmote.db"
    Store(path).close()
    old = sqlite3.connect(path)
    for table, columns in ADDED.items():
        for name in columns:
            old.execute(f"ALTER TABLE {table} DROP COLUMN {name}")
    old.execute("INSERT INTO computers (id, name, token_hash, changed_at, created_at) VALUES ('c1', 'Workbench', 'x', 0, 0)")
    old.commit()
    old.close()

    for _ in range(2):  # and opening it again changes nothing
        store = Store(path)
        assert store.one("SELECT name, cut_plug FROM computers") == {"name": "Workbench", "cut_plug": 1}
        store.close()
