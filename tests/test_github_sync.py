"""A remote snapshot must preserve relationships and never erase a local edit."""

import os
import sqlite3
import tempfile
import unittest

from core import Store
from github_sync import digest, install_snapshot, local_snapshot


class SnapshotTest(unittest.TestCase):
    def test_remote_print_and_local_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "tracker.db")
            store = Store(path)
            store.db.execute("INSERT INTO filaments "
                             "(id,name,material,created_at) VALUES (1,'Black','PLA','2026-12-16')")
            store.db.execute("INSERT INTO rolls (id,filament_id,opened_at) "
                             "VALUES (1,1,'2026-12-16')")
            store.db.execute("INSERT INTO prints (id,date,project,created_at) "
                             "VALUES (1,'2026-12-16','Bench','2026-12-16')")
            store.db.execute("INSERT INTO print_items (id,print_id,filament_id,grams) "
                             "VALUES (1,1,1,18)")
            store.db.execute("UPDATE settings SET value='UAH' WHERE key='currency'")
            store.db.commit()
            base = local_snapshot(path)
            remote = local_snapshot(path)
            remote["tables"]["prints"][0]["project"] = "Bench v2"
            remote["tables"]["print_items"][0]["grams"] = 22
            install_snapshot(remote, digest(base), path)
            self.assertEqual(store.prints()[0]["total"], 22)
            self.assertEqual(store.prints()[0]["project"], "Bench v2")
            self.assertEqual(store.get_settings()["currency"], "UAH")
            self.assertTrue(os.listdir(os.path.join(folder, "backups")))
            store.db.close()

    def test_changed_local_copy_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "tracker.db")
            store = Store(path)
            before = local_snapshot(path)
            store.db.execute("INSERT INTO filaments "
                             "(name,material,created_at) VALUES ('PETG','PETG','2026-12-16')")
            store.db.commit()
            with self.assertRaisesRegex(RuntimeError, "Local changes"):
                install_snapshot(before, digest(before), path)
            self.assertEqual(store.db.execute("SELECT COUNT(*) FROM filaments").fetchone()[0], 1)
            store.db.close()


if __name__ == "__main__":
    unittest.main()
