"""Offline checks for Grove's fixed skills and bounded information access."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch

from assistant import Assistant
from evidence_retrieval import disagreements,expanded,retrieve
from internet_research import ResearchLibrary,assessment_excerpt
from research_tasks import run
from web_access import read_page,search

ENABLED={'internet':{'enabled':True}}


def source(url='https://example.org/doc',text='The Unicode API supports input.'):
    return dict(kind='web',title='API documentation',url=url,version='digest',text=text,truncated=False,
                source_role='public web document; authority and freshness require assessment')


class InformationAccess(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def index(self):
        from knowledge import rebuild
        folder=self.root/'docs';folder.mkdir()
        for i in range(18):(folder/f'noise{i}.md').write_text('Car car car car car car car car car car.')
        (folder/'reference.md').write_text('The automobile has four wheels.')
        index=self.root/'index.db';rebuild(folder,index)
        return index

    def test_all_fixed_skills_have_bounded_unique_guidance_and_context(self):
        from coding_skills import _CONTEXT,_SKILLS,catalog,contextual
        self.assertEqual(len(catalog()),100)
        self.assertEqual(set(_CONTEXT),set(_SKILLS)-{'scope-and-plan','systematic-debugging','test-first','evidence-before-completion','review-diff','owner-controls'})
        self.assertEqual(len({row[2] for row in _SKILLS.values()}),100)
        self.assertTrue(all(len(row[2])<=300 for row in _SKILLS.values()))
        self.assertTrue(all(len(row[2])<=160 for key,row in _SKILLS.items() if key in _CONTEXT))
        self.assertTrue(all(len(keywords)>=3 for keywords in _CONTEXT.values()))
        for stage in ('plan','draft','reproduction','review'):
            self.assertLessEqual(len(contextual(stage,'a'*6000,[dict(stage='all',guidance='b'*5000),dict(stage=stage,guidance='c'*5000)])),600)
        self.assertIn('Authority:',contextual('plan','primary source authority publisher'))
        self.assertIn('Accessibility:',contextual('draft','keyboard accessibility aria'))
        self.assertIn('Migrations:',contextual('plan','update migrations/schema.sql'))

    def test_alias_strict_search_and_grounding_choose_relevant_excerpt(self):
        index=self.index()
        self.assertEqual(retrieve({'index':index},'car wheels')[0][0][0],'reference.md')
        self.assertEqual(expanded(['one','two','three'])[:3],['one','two','three'])
        bot=Assistant({'index':index,'packs_db':str(self.root/'packs.db'),'profiles':{}},self.root/'chat.db')
        with patch('assistant.books.search',return_value=[]),patch('assistant.packs08.evidence',return_value=[]):
            route,answer=bot.ask('/ground car wheels','owner','Local tools','Default')
        self.assertEqual(route,'Documents');self.assertIn('[reference.md] The automobile has four wheels.',answer)
        self.assertNotIn('noise',answer)

    def test_numeric_conflicts_support_colons_compact_units_and_equal_to(self):
        rows=disagreements([('one','Battery voltage: 5V.'),('two','Battery voltage is equal to 12 V.'),
                            ('three','Battery voltage was measured at 5.0 V.')])
        self.assertEqual(rows,[('battery voltage',[('5','V',[1,3]),('12','V',[2])])])

    def test_assessment_selects_a_relevant_exact_window_and_keeps_full_note(self):
        text='noise '*1000+'Unicode API supports input. '+'tail '*1000
        excerpt,offset=assessment_excerpt('Unicode API',text)
        self.assertGreater(offset,0);self.assertEqual(len(excerpt),4000)
        self.assertIn('Unicode API supports input.',excerpt);self.assertEqual(excerpt,text[offset:offset+4000])
        library=ResearchLibrary(self.root,'owner');note=library.record('Does Unicode API support input?',[source(text=text)])
        bot=Mock(cfg={'models':{'model':'ollama:installed'}})
        bot._code_completion.return_value=json.dumps(dict(verdict='supported',explanation='The excerpt states support.',citations=[dict(source=1,quote='Unicode API supports input.')]))
        result=library.assess(note['id'],bot,'model',ENABLED)
        self.assertEqual(result['assessment']['verdict'],'supported')
        prompt=json.loads(bot._code_completion.call_args.args[3])['sources'][0]
        self.assertGreater(prompt['excerpt_offset'],0);self.assertTrue(prompt['truncated'])
        self.assertIn('Unicode API supports input.',prompt['text']);self.assertEqual(library.get(note['id'])['sources'][0]['text'],text)
        self.assertEqual(library.get(note['id'])['status'],'evidence_collected_not_verified')

    def test_mixed_assessment_requires_distinct_quotes_and_rejects_duplicates(self):
        library=ResearchLibrary(self.root,'owner');note=library.record('What changed?',[source(text='Unicode is supported. Unicode is not supported.')])
        bot=Mock(cfg={'models':{'model':'ollama:installed'}})
        def assessment(quotes):return json.dumps(dict(verdict='mixed',explanation='The excerpt contains both statements.',citations=[dict(source=1,quote=quote) for quote in quotes]))
        bot._code_completion.return_value=assessment(['Unicode is supported.','Unicode is supported.'])
        with self.assertRaisesRegex(ValueError,'Duplicate'):library.assess(note['id'],bot,'model',ENABLED)
        bot._code_completion.return_value=assessment(['Unicode is supported.'])
        with self.assertRaisesRegex(ValueError,'two distinct'):library.assess(note['id'],bot,'model',ENABLED)
        bot._code_completion.return_value=assessment(['Unicode is supported.','Unicode is not supported.'])
        self.assertEqual(library.assess(note['id'],bot,'model',ENABLED)['assessment']['verdict'],'mixed')
        second=library.record('What changed?',[source(text='Unicode is supported.'),source('https://other.example.org/doc','Unicode is supported.')])
        bot._code_completion.return_value=json.dumps(dict(verdict='mixed',explanation='Same quote from two sources.',citations=[dict(source=1,quote='Unicode is supported.'),dict(source=2,quote='Unicode is supported.')]))
        with self.assertRaisesRegex(ValueError,'two distinct'):library.assess(second['id'],bot,'model',ENABLED)

    def test_task_ranks_discovered_sources_and_retains_three_without_extra_model_calls(self):
        library=ResearchLibrary(self.root,'owner');bot=Mock(cfg={'models':{'model':'ollama:installed'}})
        bot._code_completion.side_effect=[json.dumps(dict(missing_information=['Unicode API support'],queries=['Unicode API docs'])),
                                          json.dumps(dict(verdict='insufficient_evidence',explanation='The excerpts do not establish the claim.',citations=[]))]
        urls=['https://shop.example.org/shopping','https://docs.example.org/api','https://other.example.org/unicode','https://example.org/reference']
        results={'results':[dict(url=urls[0],title='Shopping'),dict(url=urls[1],title='Unicode API support documentation'),
                            dict(url=urls[2],title='Unicode API support'),dict(url=urls[3],title='Unicode API reference')]}
        with patch('web_access.search',return_value=results) as discover,patch('web_access.read_page',side_effect=lambda url:source(url)) as read:
            result=run(library,'Unicode API support',bot,'model',ENABLED)
        self.assertEqual([call.args[0] for call in read.call_args_list],urls[1:])
        self.assertEqual(result['readable_sources'],3);self.assertEqual(len(result['note']['sources']),3)
        self.assertEqual(len(result['source_hosts']),3);self.assertEqual(bot._code_completion.call_count,2);discover.assert_called_once()

    def test_task_refines_one_source_and_preserves_safe_failure_details(self):
        library=ResearchLibrary(self.root,'owner');bot=Mock(cfg={'models':{'model':'ollama:installed'}})
        bot._code_completion.side_effect=[json.dumps(dict(missing_information=['Unicode API support'],queries=['Unicode docs'])),
                                          json.dumps(dict(verdict='insufficient_evidence',explanation='Not established.',citations=[]))]
        first='https://example.org/first';second='https://docs.example.org/second'
        def discovery(query,config):return {'results':[{'url':first if query=='Unicode docs' else second}]}
        with patch('web_access.search',side_effect=discovery) as discover,patch('web_access.read_page',side_effect=lambda url:source(url)) as read:
            result=run(library,'Unicode API support',bot,'model',ENABLED)
        self.assertEqual(discover.call_count,2);self.assertEqual(read.call_count,2);self.assertEqual(result['followup']['readable_sources'],2)
        self.assertIn('corroboration',result['followup']['reason']);self.assertEqual(result['readable_sources'],2)
        bot._code_completion.reset_mock();bot._code_completion.side_effect=None;bot._code_completion.return_value=json.dumps(dict(missing_information=['Unicode API'],queries=['Unicode docs']))
        with patch('web_access.search',return_value={'results':[{'url':first}]}),patch('web_access.read_page',side_effect=ValueError('Web source returned HTTP 403; token=private')):
            failed=run(library,'Unicode API',bot,'model',ENABLED)
        self.assertEqual(failed['status'],'no_readable_evidence');self.assertEqual(failed['failures'][0]['reason'],'access_denied')
        self.assertNotIn('private',json.dumps(failed));self.assertEqual(bot._code_completion.call_count,1)
        bot._code_completion.reset_mock();bot._code_completion.return_value=json.dumps(dict(missing_information=['Unicode API'],queries=['Unicode docs']))
        with patch('web_access.search',return_value={'results':[{'url':first}]}),patch('web_access.read_page',side_effect=OSError('sensitive internal detail')):
            failed=run(library,'Unicode API',bot,'model',ENABLED)
        self.assertEqual(failed['failures'][0]['reason'],'read_unavailable');self.assertNotIn('sensitive',json.dumps(failed))

    def test_model_query_cannot_supply_an_arbitrary_url_or_command(self):
        library=ResearchLibrary(self.root,'owner');bot=Mock(cfg={'models':{'model':'ollama:installed'}})
        for query in ('https://example.org/private','file:///etc/passwd','docs; rm -rf /','sudo rm -rf /','javascript:alert(1)'):
            bot._code_completion.return_value=json.dumps(dict(missing_information=['API'],queries=[query]))
            with self.subTest(query=query),patch('web_access.search') as discover,patch('web_access.read_page') as read:
                with self.assertRaisesRegex(ValueError,'cannot contain URLs or commands'):run(library,'API',bot,'model',ENABLED)
                discover.assert_not_called();read.assert_not_called()

    def test_html_prefers_main_content_and_reports_noscript_without_executing(self):
        html=b'<html><head><title>API</title></head><body><nav>Navigation only</nav><main><h1>API guide</h1><p>'+b'Useful Unicode API documentation. '*5+b'</p><noscript>Enable JavaScript to continue.</noscript></main><footer>Footer only</footer></body></html>'
        with patch('web_access.read_bytes',return_value=dict(url='https://example.org/doc',body=html,content_type='text/html',etag=None,last_modified=None)):
            page=read_page('https://example.org/doc')
        self.assertEqual(page['title'],'API');self.assertIn('Useful Unicode',page['text']);self.assertNotIn('Navigation',page['text']);self.assertNotIn('Footer',page['text']);self.assertTrue(page['javascript_required'])

    def test_search_parses_alternate_anchors_and_deduplicates_configured_results(self):
        html=b'<a class="result-link" href="https://example.org/doc">API <b>guide</b></a><div class="result-snippet">Useful <a href="https://example.org/other">reference</a> text</div>'
        with patch('web_access.read_bytes',return_value={'body':html}):
            rows=search('API',ENABLED)['results']
        self.assertEqual(rows,[dict(title='API guide',url='https://example.org/doc',snippet='Useful reference text')])
        config={'internet':{'enabled':True,'search':{'provider':'searxng','url':'https://search.example.org/search'}}}
        data={'results':[{'url':'https://example.org/doc','title':' API ','description':None,'content':' Useful '},
                         {'url':'https://example.org/doc#duplicate','title':'Duplicate'}]}
        with patch('web_access.read_bytes',return_value={'body':json.dumps(data).encode()}):
            rows=search(' API ',config)['results']
        self.assertEqual(rows,[dict(title='API',url='https://example.org/doc',snippet='Useful')])


if __name__=='__main__':unittest.main()
