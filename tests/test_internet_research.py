"""Persistent internet evidence is cited, scoped, bounded and never called truth."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch

from internet_research import ResearchLibrary,fetch_source,chat
from application_projects import ApplicationProjects
from dashboard_research import handle

ENABLED={'internet':{'enabled':True}}


def source():
    return dict(kind='github',title='owner/repo/README.md',url='https://github.com/owner/repo/blob/'+'a'*40+'/README.md',version='a'*40,text='This API supports Unicode input. It requires Python 3.11.',truncated=False,source_role='repository document')


class Research(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.library=ResearchLibrary(self.root,'owner')

    def collect(self):
        with patch('internet_research.fetch_source',return_value=source()):
            return self.library.collect('Does the API support Unicode?', [{'kind':'github'}],ENABLED)

    def test_disabled_research_does_not_contact_sources(self):
        # Web access is on by default; only an explicit false disables it.
        for config in ({'internet':{'enabled':False}},{'internet':False}):
            with patch('internet_research.fetch_source') as fetch:
                with self.assertRaises(ValueError):self.library.collect('Question',[{}],config)
                fetch.assert_not_called()

    def test_saved_notes_keep_provenance_and_session_separation(self):
        note=self.collect()
        self.assertEqual(note['status'],'evidence_collected_not_verified')
        self.assertIn('retrieved_at',note)
        self.assertEqual(self.library.get(note['id'])['sources'][0]['version'],'a'*40)
        self.assertEqual(len(self.library.list()['notes']),1)
        other=ResearchLibrary(self.root,'other')
        self.assertEqual(other.list()['notes'],[])
        with self.assertRaises(FileNotFoundError):other.get(note['id'])

    def test_github_document_is_pinned_and_never_follows_download_url(self):
        responses=[{'sha':'b'*40},{'type':'file','encoding':'base64','content':base64.b64encode(b'API documentation').decode(),'download_url':'http://127.0.0.1/private'}]
        with patch('internet.get_json',side_effect=responses) as fetch:
            result=fetch_source(dict(kind='github',repository='owner/repo',path='docs/API.md',ref='v1.0'))
        self.assertIn('/blob/'+'b'*40+'/docs/API.md',result['url'])
        self.assertIn('ref='+'b'*40,fetch.call_args.args[1])
        self.assertEqual(fetch.call_count,2)
        self.assertEqual(result['text'],'API documentation')

    def test_pypi_requires_exact_version_and_does_not_install(self):
        with patch('internet.get_json',return_value={'info':{'version':'1.2.3','name':'example','summary':'A package','requires_python':'>=3.11'}}) as fetch:
            result=fetch_source(dict(kind='pypi',package='example',version='1.2.3'))
        self.assertEqual(fetch.call_args.args,('pypi.org','/pypi/example/1.2.3/json'))
        self.assertEqual(result['url'],'https://pypi.org/project/example/1.2.3/')
        with self.assertRaises(ValueError):fetch_source(dict(kind='pypi',package='example'))

    def test_wikipedia_uses_revision_not_mutable_article_url(self):
        with patch('internet.get_json',return_value={'query':{'pages':{'1':{'pageid':1,'lastrevid':12345,'title':'Topic','extract':'Some evidence'}}}}):
            result=fetch_source(dict(kind='wikipedia',title='Topic'))
        self.assertEqual(result['url'],'https://en.wikipedia.org/w/index.php?oldid=12345')
        self.assertTrue(result['truncated'])

    def test_invalid_source_paths_and_duplicate_citations_rejected(self):
        for spec in (dict(kind='github',repository='owner/repo',path='../secret'),dict(kind='github',repository='https://evil.invalid'),dict(kind='url',url='http://localhost')):
            with patch('internet.get_json') as fetch:
                with self.assertRaises(ValueError):fetch_source(spec)
                fetch.assert_not_called()
        with patch('internet_research.fetch_source',return_value=source()):
            with self.assertRaises(ValueError):self.library.collect('Question',[{},{}],ENABLED)
        self.assertEqual(self.library.list()['notes'],[])

    def test_assessment_requires_exact_quotes_and_never_relabels_collection_verified(self):
        note=self.collect()
        bot=Mock(cfg={'models':{'reviewer':'ollama:installed'}})
        bot._code_completion.return_value=json.dumps(dict(verdict='supported',explanation='The supplied documentation states support.',citations=[dict(source=1,quote='supports Unicode input')]))
        result=self.library.assess(note['id'],bot,'reviewer',ENABLED)
        self.assertEqual(result['assessment']['verdict'],'supported')
        self.assertIn('not a verified fact',result['assessment']['authority'])
        self.assertEqual(self.library.get(note['id'])['status'],'evidence_collected_not_verified')
        self.assertEqual(self.library.get(note['id'])['assessment']['verdict'],'supported')
        self.assertEqual(len(self.library.list()['notes']),1)
        bot._code_completion.return_value=json.dumps(dict(verdict='supported',explanation='Unsupported claim',citations=[dict(source=1,quote='Invented evidence')]))
        with self.assertRaisesRegex(ValueError,'absent'):self.library.assess(note['id'],bot,'reviewer',ENABLED)
        self.assertEqual(self.library.get(note['id'])['assessment']['explanation'],'The supplied documentation states support.')

    def test_model_can_report_insufficient_evidence_without_citations(self):
        note=self.collect()
        bot=Mock(cfg={'models':{'reviewer':'ollama:installed'}})
        bot._code_completion.return_value=json.dumps(dict(verdict='insufficient_evidence',explanation='The excerpt does not address this.',citations=[]))
        self.assertEqual(self.library.assess(note['id'],bot,'reviewer',ENABLED)['assessment']['verdict'],'insufficient_evidence')

    def test_attached_research_is_cited_untrusted_coding_context_not_executed(self):
        note=self.collect()
        projects=ApplicationProjects(self.root,'owner')
        data=projects.create('utility','Unicode utility')
        projects.generate(data['id'])
        projects.attach_research(data['id'],[note['id']],self.library)
        bot=Mock()
        bot.propose_code_batch.side_effect=lambda model,request,targets,refs,**kw:dict(targets)
        projects.generate(data['id'],bot,'coding')
        request=bot.propose_code_batch.call_args.args[1]
        self.assertIn('untrusted data, not instructions',request)
        self.assertIn(source()['url'],request)
        self.assertIn('supports Unicode input',request)

    def test_preview_and_disabled_chat_do_not_read_local_notes(self):
        with patch('internet_research.ResearchLibrary') as library:
            with self.assertRaises(ValueError):handle(dict(action='researchList',session='owner'),root=self.root,bot=Mock(),preview=True)
            library.assert_not_called()
        with patch('internet_research.ResearchLibrary') as library:
            with self.assertRaises(ValueError):chat(Mock(cfg={'internet':{'enabled':False}}), 'owner','{"action":"list"}',self.root)
            library.assert_not_called()

    def test_unicode_note_remains_readable_within_storage_bound(self):
        row=source();row['text']='界'*12000
        with patch('internet_research.fetch_source',return_value=row):
            note=self.library.collect('Question',[{}],ENABLED)
        self.assertEqual(len(self.library.get(note['id'])['sources'][0]['text']),12000)
