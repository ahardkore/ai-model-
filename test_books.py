from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import books
from assistant import Assistant
from memory import history


class Library(unittest.TestCase):
    def setUp(self):
        root=TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root=Path(root.name)
        self.db=self.root/'store.db'
        self.file=self.root/'volume.txt'
        self.file.write_text('Mira built Solis in 2018. '+('The road disappeared into the mist. '*2500)+'Jon built Lumen in 1902.')

    def test_entire_book(self):
        books.learn(self.db,'a',self.file)
        self.assertIn('Already',books.learn(self.db,'a',self.file))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(''.join(r[0] for r in db.execute('SELECT body FROM book_text ORDER BY seq')),self.file.read_text())
        bot=Assistant(dict(profiles={'Default':''},index=False),self.db)
        for q,expected in [('Who built Solis?','Mira'),('/ask Who built Lumen?','Jon'),('/book 1 mist','mist'),('/passage 1 1','Mira')]:
            route,text=bot.ask(q,'a','Local tools','Default')
            self.assertEqual(route,'Library')
            self.assertIn(expected,text)
        output=io.StringIO()
        books.export(self.db,'a',output)
        self.assertEqual(len(output.getvalue().splitlines()),10)
        self.assertEqual(json.loads(output.getvalue().splitlines()[0])['assistant'],'Mira')

    def test_isolation(self):
        for session in ['a','b']:
            books.learn(self.db,session,self.file)
        self.assertNotIn('Mira',books.command(self.db,'b','/passage 1 1'))
        books.command(self.db,'b','/removebook 1')
        self.assertIn('Mira',books.reply(self.db,'a','Solis'))
        history(self.db,'a',clear=True)
        self.assertFalse(books.reply(self.db,'a','Solis'))
        self.assertIn('Mira',books.reply(self.db,'b','Solis'))
        books.command(self.db,'b','/removebook 2')
        self.assertFalse(books.reply(self.db,'b','Solis'))

    def test_rollback(self):
        with self.assertRaises(ValueError):
            books.learn(self.db,'a',self.file,max_chars=2000)
        self.assertFalse(books.reply(self.db,'a','Solis'))
        self.assertIn('No books',books.command(self.db,'a','/books'))

    def test_archive_formats(self):
        epub=self.root/'one.epub'
        with ZipFile(epub,'w') as z:
            z.writestr('META-INF/container.xml','<container><rootfile full-path="a/book.opf"/></container>')
            z.writestr('a/book.opf','<package><manifest><item id="a" href="two.xhtml"/><item id="b" href="one.xhtml"/></manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
            z.writestr('a/one.xhtml','<p>First</p>')
            z.writestr('a/two.xhtml','<p>Second</p>')
        self.assertEqual([s.strip() for _,s in books.sections(epub,epub.name)],['First','Second'])
        doc=self.root/'two.docx'
        with ZipFile(doc,'w') as z:
            z.writestr('word/document.xml','<w:document xmlns:w="urn:test"><w:p><w:r><w:t>Word</w:t></w:r></w:p></w:document>')
        self.assertEqual(list(books.sections(doc,doc.name)),[('body','Word\n')])

    def test_pdf(self):
        try:
            from pypdf import PdfWriter
            from pypdf.generic import DecodedStreamObject,DictionaryObject,NameObject
        except ImportError:
            self.skipTest('Optional PDF reader')
        pdf=self.root/'pages.pdf'
        writer=PdfWriter()
        for word in ['Cedar','Willow']:
            page=writer.add_blank_page(width=300,height=300)
            font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
            page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
            content=DecodedStreamObject()
            content.set_data(f'BT /F1 12 Tf 20 200 Td ({word}) Tj ET'.encode())
            page[NameObject('/Contents')]=content
        writer.write(pdf)
        books.learn(self.db,'a',pdf)
        self.assertIn('page 2',books.reply(self.db,'a','Willow'))
