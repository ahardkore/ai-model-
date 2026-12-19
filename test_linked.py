from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
import books


class LinkedTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=self.root/'test.db'
        for name,text in [('history','Ada built North. She built West. It uses coal.'),
                          ('guide','West is located in Sol. Sol is in Riva.\n1. Close the lid.\n2. Press start.')]:
            path=self.root/(name+'.txt')
            path.write_text(text)
            books.learn(self.db,'a',path)

    def ask(self,q):
        return books.command(self.db,'a',q)

    def test_path(self):
        result=self.ask('/trace Ada > -builder > location > location')
        self.assertIn('Riva',result)
        self.assertIn('She built West',result)
        self.assertIn('guide.txt',result)
        self.assertNotIn('Riva',books.command(self.db,'b','/trace West > location > location'))
        self.assertIn('Press start',self.ask('/steps 2'))
        self.assertIn('coal',self.ask('/trace West > resource'))
        self.assertNotIn('coal',self.ask('/trace North > resource'))

    def test_examples(self):
        out=io.StringIO()
        books.export(self.db,'a',out)
        r=json.loads(out.getvalue().splitlines()[0])
        self.assertEqual(r['via'],'West')
        self.assertEqual(r['assistant'],'Sol')
        self.assertEqual(len(r['source']),2)

    def test_vectors(self):
        from library_vectors import build
        with closing(sqlite3.connect(self.db)) as db,db:
            build(db,'a')
        self.assertIn('guide.txt',self.ask('/semantic lid'))
        self.assertNotIn('guide.txt',books.command(self.db,'b','/semantic lid'))
        self.ask('/removebook 2')
        self.assertNotIn('guide.txt',self.ask('/semantic lid'))

    def test_consolidation(self):
        from consolidate import consolidate
        out=consolidate(self.db,'a',self.root,steps=1,limit=4)
        self.assertTrue((out/'reader.grove').exists())
        self.assertEqual(consolidate(self.db,'a',self.root,steps=1,limit=4),out)

    @unittest.skipUnless(os.environ.get('TESSDATA_PREFIX'),'Optional English OCR data')
    def test_scan(self):
        from PIL import Image,ImageDraw,ImageFont
        image=Image.new('RGB',(1100,240),'white')
        ImageDraw.Draw(image).text((30,70),'Mira built Solis in 1911.',font=ImageFont.truetype('DejaVuSans.ttf',58),fill='black')
        for fmt in ('png','pdf'):
            file=self.root/('scan.'+fmt)
            image.save(file)
            books.learn(self.db,fmt,file,ocr=True)
            self.assertIn('Mira',books.reply(self.db,fmt,'Who built Solis?'))
