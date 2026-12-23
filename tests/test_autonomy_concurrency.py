"""State races and recovery tests: no network, models, or generated execution."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from autonomy_store import DispatchBusy, Store, dispatch_lock
from autonomy_briefing import briefing


class ReceiptStore(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.store=Store(self.root)

    def test_old_unknown_receipt_is_not_hidden_by_terminal_history(self):
        identifier='a'*32
        self.store.put('dispatch',identifier,dict(worker='pi',state='unknown',updated=0))
        with self.store.connect() as db:
            for index in range(1100):
                self.store.write(db,'dispatch',format(index,'032x'),dict(worker='other',state='done',updated=index+1))
        self.assertFalse(any(row['id']==identifier for row in self.store.rows('dispatch',1000)))
        self.assertEqual(self.store.pending_dispatches()[0]['id'],identifier)
        self.assertEqual(self.store.pending_dispatches(limit=1,worker='pi')[0]['id'],identifier)
        self.assertEqual(briefing(self.root)['unresolved_jobs'][0]['id'],identifier)

    def test_worker_filter_is_applied_before_pending_display_limit(self):
        with self.store.connect() as db:
            for index in range(1001):
                self.store.write(db,'dispatch',format(index,'032x'),dict(worker='other',state='unknown'))
            self.store.write(db,'dispatch','f'*32,dict(worker='target',state='unknown'))
        self.assertEqual(self.store.pending_dispatches(limit=1,worker='target')[0]['id'],'f'*32)

    def test_stale_snapshot_cannot_overwrite_owner_decision(self):
        identifier='a'*32
        original=dict(worker='pi',state='unknown',updated=1)
        self.store.put('dispatch',identifier,original)
        resolved=dict(original,state='abandoned',owner_resolved=True,updated=2)
        self.store.put('dispatch',identifier,resolved)
        self.assertFalse(self.store.compare_and_put('dispatch',identifier,original,dict(original,state='running')))
        self.assertEqual(self.store.get('dispatch',identifier),resolved)
        self.assertEqual(self.store.pending_dispatches(),[])

    def test_compare_and_put_updates_pending_index_atomically(self):
        identifier='b'*32
        original=dict(worker='pi',state='queued')
        self.assertTrue(self.store.compare_and_put('dispatch',identifier,None,original))
        self.assertEqual(len(self.store.pending_dispatches()),1)
        self.assertTrue(self.store.compare_and_put('dispatch',identifier,original,dict(original,state='done')))
        self.assertEqual(self.store.pending_dispatches(),[])

    def test_legacy_ledger_reads_without_migration_then_migrates_on_writer_open(self):
        root=self.root/'legacy'
        root.mkdir()
        path=root/'autonomy.sqlite3'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE records (category TEXT,id TEXT,data TEXT NOT NULL,PRIMARY KEY(category,id))')
            db.execute('INSERT INTO records VALUES (?,?,?)',('dispatch','c'*32,json.dumps(dict(worker='pi',state='unknown'))))
            for index in range(1100):
                db.execute('INSERT INTO records VALUES (?,?,?)',('dispatch',format(index,'032x'),json.dumps(dict(worker='other',state='done'))))
        before=path.read_bytes()
        self.assertEqual(Store(root,readonly=True).pending_dispatches()[0]['id'],'c'*32)
        self.assertEqual(path.read_bytes(),before)
        with sqlite3.connect(path) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='pending_dispatch'").fetchone())
        migrated=Store(root)
        self.assertEqual(migrated.pending_dispatches()[0]['id'],'c'*32)
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM records').fetchone()[0],1101)
            self.assertEqual(db.execute('SELECT count(*) FROM pending_dispatch').fetchone()[0],1)

    def test_worker_lock_excludes_other_coordinators_and_releases_on_failure(self):
        with self.assertRaisesRegex(ValueError,'synthetic'):
            with dispatch_lock(self.root,'pi'):
                with self.assertRaises(DispatchBusy):
                    with dispatch_lock(self.root,'pi'):pass
                with dispatch_lock(self.root,'different-worker'):pass
                raise ValueError('synthetic')
        with dispatch_lock(self.root,'pi'):pass
        with self.assertRaises(ValueError):
            with dispatch_lock(self.root,'../outside'):pass
