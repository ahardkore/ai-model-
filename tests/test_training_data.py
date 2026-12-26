"""Document quality, holdout isolation, real PDF extraction and early-stop tests."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from training_data import prepare, prepare_file, pdf_pages
from book_jobs import BookJobs
from studio import Studio


def make_pdf(path, count=5, encrypted=False, blank=False):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer=PdfWriter()
    for i in range(count):
        page=writer.add_blank_page(width=612,height=792)
        if blank:
            continue
        font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
        lines=['Workshop Manual',f'Chapter {i+1}',f'The unique instrument {i+1} has a calibrated capacity of {25+i} units.',
               f'Use station {i+1} and verify its measurement before recording the result.',
               f'The operating limit for this page is {60+i} degrees and must be checked.', 'Public sample footer', str(i+1)]
        content='BT /F1 12 Tf 40 750 Td\n'+'\n0 -20 Td\n'.join('('+line+') Tj' for line in lines)+'\nET'
        stream=DecodedStreamObject();stream.set_data(content.encode('ascii'))
        page[NameObject('/Contents')]=writer._add_object(stream)
    if encrypted:
        writer.encrypt('private')
    writer.write(path)


class DocumentPreparation(unittest.TestCase):
    def setUp(self):
        # Preparation uploads and OCR are part of the desktop API; the Pi Zero W
        # profile refuses OCR, so pin the profile off here.
        profile=patch.dict(os.environ,{'GROVE_PROFILE':'off'})
        profile.start();self.addCleanup(profile.stop)
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name)

    def test_pdf_extraction_cleanup_sources_and_disjoint_holdout(self):
        path=self.root/'manual.pdf';make_pdf(path)
        data=prepare_file(path,path.name)
        self.assertEqual(data['report']['pages'],5)
        self.assertEqual(data['encoding'],'byte')
        self.assertNotIn('Workshop Manual',data['content'])
        self.assertNotIn('Public sample footer',data['validation'])
        self.assertIn('instrument 1',data['content'])
        self.assertIn('instrument 5',data['validation'])
        self.assertEqual(data['report']['validation_sources'],['page 5'])
        self.assertFalse(set(data['report']['train_sources']) & set(data['report']['validation_sources']))

    def test_exact_duplicates_and_blank_pages_are_reported(self):
        paragraph='This is a long shared paragraph about battery safety and careful handling of electrical connections.'
        data=prepare([('page 1',paragraph+'\n\n'+'alpha '*30),('page 2',paragraph+'\n\n'+'beta '*30),
                      ('page 3',paragraph+'\n\n'+'gamma '*30),('page 4',paragraph+'\n\n'+'gamma '*30),('page 5','')])
        self.assertEqual(data['report']['duplicate_pages'],1)
        self.assertEqual(data['report']['empty_pages'],['page 5'])
        self.assertNotIn(paragraph,data['validation'])
        self.assertTrue(data['validation'])
        self.assertTrue(any('incomplete' in w for w in data['report']['warnings']))

    def test_unicode_hyphenation_is_opt_in_and_small_holdout_is_honest(self):
        text='The operator reads a well-\nknown label with ﬁne print. Café 世界. '*5
        raw=prepare([('page 1',text)],remove_headers=False)
        self.assertIn('well- known',raw['content'])
        self.assertIn('fine',raw['content']);self.assertIn('世界',raw['content'])
        self.assertEqual(raw['validation'],'')
        joined=prepare([('page 1',text)],rejoin=True)
        self.assertIn('wellknown',joined['content'])
        self.assertTrue(any('legitimate' in w for w in joined['report']['warnings']))

    def test_encrypted_blank_and_over_limit_pdfs_fail_actionably(self):
        path=self.root/'protected.pdf';make_pdf(path,encrypted=True)
        with self.assertRaisesRegex(ValueError,'password-protected'):
            prepare_file(path,path.name)
        path=self.root/'blank.pdf';make_pdf(path,blank=True)
        with self.assertRaisesRegex(ValueError,'OCR'):
            prepare_file(path,path.name)
        path=self.root/'large.pdf';make_pdf(path)
        with patch('training_data.MAX_PAGES',2),self.assertRaisesRegex(ValueError,'page preparation limit'):
            list(pdf_pages(path))
        with patch('training_data.MAX_TEXT',20),self.assertRaisesRegex(ValueError,'preparation limit'):
            prepare([('page 1','x'*21)])

    def test_ocr_is_explicit_and_keeps_pdf_identity_for_extensionless_upload(self):
        path=self.root/'upload';path.write_bytes(b'not opened by fake OCR')
        with patch('scan_book.scan',return_value=iter([('page 1 OCR','readable text '*20)])) as scan:
            data=prepare_file(path,'original.pdf',ocr=True)
            self.assertIn('readable text',data['content'])
            self.assertEqual(scan.call_args.args[1],'document.pdf')
        with patch('scan_book.scan',side_effect=ImportError('not installed')):
            with self.assertRaisesRegex(ValueError,'OCR is optional'):
                prepare_file(path,'scan.pdf',ocr=True)

    def test_bounded_real_preparation_job_and_session_isolation(self):
        path=self.root/'manual.pdf';make_pdf(path)
        jobs=BookJobs(root=self.root/'jobs',timeout=20)
        folder=tempfile.TemporaryDirectory();(Path(folder.name)/'upload').write_bytes(path.read_bytes())
        token=jobs.start_preparation('a',folder,path.name,dict(remove_headers=True,layout=False,ocr=False,rejoin=False))
        with self.assertRaisesRegex(ValueError,'Unknown job'):
            jobs.get(token,'b')
        deadline=time.monotonic()+15
        while True:
            result=jobs.get(token,'a')
            if result['state']=='done':break
            self.assertLess(time.monotonic(),deadline);time.sleep(.03)
        self.assertNotIn('error',result)
        self.assertTrue(result['validation'])
        self.assertFalse((jobs.root/token/'upload').exists())

    def test_early_stopping_saves_best_and_resumable_checkpoint(self):
        import numpy as np
        import tiny
        state,best=self.root/'state.npz',self.root/'best.npz'
        with patch('tiny.evaluate',side_effect=[1.,2.,3.]),redirect_stdout(StringIO()) as log:
            tiny.train('abc abc abc',steps=20,width=8,context=4,heads=2,
                       checkpoint=state,best=best,validation='abc cab',eval_every=2,patience=2)
        self.assertIn('Early stopping at step 4',log.getvalue())
        self.assertTrue(best.exists())
        with np.load(state,allow_pickle=False) as saved:
            self.assertEqual(int(saved['step']),4)
        with redirect_stdout(StringIO()):
            tiny.train('abc abc abc',steps=1,width=8,context=4,heads=2,
                       checkpoint=state,resume=True,validation='abc cab',eval_every=2,patience=2)
        with np.load(state,allow_pickle=False) as saved:
            self.assertEqual(int(saved['step']),5)
        with self.assertRaisesRegex(ValueError,'requires separate validation'):
            tiny.train('abc abc',1,patience=2)

    def test_studio_validates_and_forwards_early_stopping(self):
        studio=Studio(self.root,dict(models={},profiles={}))
        request=dict(action='train',steps=20,width=8,heads=2,layers=1,context=4,merges=0,
                     encoding='byte',content='abc abc',validation='cab cab',eval_every=5,patience=2)
        with patch('studio.subprocess.Popen') as launch:
            studio.action(request)
        args=launch.call_args.args[0]
        self.assertEqual(args[args.index('--patience')+1],'2')
        self.assertEqual(args[args.index('--eval-every')+1],'5')
        self.assertIn('--best',args)

    def test_http_preparation_upload_is_explicit_bounded_and_disabled_in_preview(self):
        import dashboard
        from http.client import HTTPConnection
        from threading import Thread
        from types import SimpleNamespace
        server=dashboard.BoundedHTTPServer(('127.0.0.1',0),dashboard.Handler)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        captured={}
        def start(session,folder,name,options):
            captured.update(session=session,name=name,options=options,body=(Path(folder.name)/'upload').read_bytes())
            folder.cleanup();return 'accepted-preparation'
        jobs=SimpleNamespace(start_preparation=start)
        def post(preview=False,pi=True):
            conn=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            headers={'Host':'127.0.0.1:8080','X-Session':'school','X-Book':'sample.pdf','X-OCR':'1'}
            if pi:headers['X-Pi']='1'
            with patch.object(dashboard,'args',SimpleNamespace(preview=preview),create=True), \
                 patch.object(dashboard,'bot',SimpleNamespace(db=self.root/'db'),create=True), \
                 patch.object(dashboard,'analysis_jobs',jobs), \
                 patch.object(dashboard.Handler,'authorized',return_value=True):
                conn.request('POST','/prepare-training',body=b'PDF input',headers=headers)
                response=conn.getresponse();result=response.status,json.loads(response.read()) if pi else response.read()
            conn.close();return result
        self.assertEqual(post(pi=False)[0],403)
        self.assertEqual(post(preview=True)[0],400)
        self.assertEqual(post(),(202,{'job':'accepted-preparation'}))
        self.assertEqual(captured['session'],'school')
        self.assertEqual(captured['body'],b'PDF input')
        self.assertTrue(captured['options']['ocr'])
        self.assertTrue(captured['options']['remove_headers'])

    def test_nonfinite_validation_does_not_export_a_best_model(self):
        import tiny
        best=self.root/'best.npz'
        with patch('tiny.evaluate',return_value=float('nan')),self.assertRaisesRegex(ValueError,'non-finite'):
            tiny.train('abc abc abc',1,width=8,heads=2,context=4,validation='cab cab',best=best)
        self.assertFalse(best.exists())

    def test_standalone_year_is_not_silently_removed_as_a_page_number(self):
        text='2024\n'+'Recorded operating notes for the instrument. '*5
        result=prepare([('page 1',text)])
        self.assertIn('2024',result['content'])

    def test_cli_writes_reviewable_json_and_never_overwrites_it(self):
        source=self.root/'text.txt';source.write_text('Public training sample. '*20)
        output=self.root/'prepared.json'
        command=[sys.executable,str(Path(__file__).resolve().parents[1]/'training_data.py'),str(source),str(output)]
        first=subprocess.run(command,capture_output=True,text=True,timeout=10)
        self.assertEqual(first.returncode,0,first.stderr)
        original=output.read_bytes();data=json.loads(original)
        self.assertEqual(data['format'],'grove-training-1');self.assertIn('Public training',data['content'])
        second=subprocess.run(command,capture_output=True,text=True,timeout=10)
        self.assertNotEqual(second.returncode,0);self.assertEqual(output.read_bytes(),original)
