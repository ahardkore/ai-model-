import sqlite3
from contextlib import closing
import tempfile
from pathlib import Path
import unittest
import books
from memory import history


class Graph(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=self.root/'store.db'
        self.add('history.md','# Origins\nMira built Solis in 1911.\n# Expansion\nLumen was designed by Kai in 1892.')
        self.add('atlas.txt','Solis is located in Bergen. The automobile crossed the valley.')

    def add(self,name,text):
        file=self.root/name
        file.write_text(text)
        books.learn(self.db,'s',file)

    def ask(self,q):
        return books.command(self.db,'s',q)

    def test_link(self):
        q='/book Where is the project Mira built?'
        result=self.ask(q)
        for term in ['Bergen','history.md','atlas.txt']:
            self.assertIn(term,result)
        self.assertNotIn('Bergen',books.command(self.db,'other',q))
        self.assertIn('Kai',self.ask('/connect Who designed Lumen?'))
        self.assertIn('automobile',self.ask('/book 2 car'))

    def test_outline(self):
        self.assertIn('2. Expansion',self.ask('/outline 1'))
        result=self.ask('/digest 1 2')
        self.assertIn('Kai',result)
        self.assertNotIn('Mira',result)
        events=self.ask('/timeline')
        self.assertLess(events.index('1892'),events.index('1911'))

    def test_conflicts(self):
        self.add('other.txt','Solis is in Oslo.')
        self.assertIn('Oslo',self.ask('/conflicts Solis'))
        self.assertIn('Multiple source values',self.ask('/book Where is Solis?'))
        self.ask('/removebook 3')
        self.assertNotIn('Oslo',self.ask('/conflicts'))
        history(self.db,'s',clear=True)
        self.assertNotIn('1911',self.ask('/timeline'))

    def test_old_database(self):
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute('DROP TABLE chapters')
            db.execute('DROP TABLE edges')
        self.assertIn('Mira',self.ask('/connect Who built Solis?'))
        self.assertIn('Origins',self.ask('/outline 1'))
