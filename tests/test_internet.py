"""Public-source lookups (on by default), fixed egress and bounded handling."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from internet import get_json, is_enabled, lookup, MAX_BYTES

ENABLED={'internet':{'enabled':True}}


class Internet(unittest.TestCase):
    def test_disabled_is_network_free(self):
        # Only an explicit false disables web access; it stays network-free.
        for config in ({'internet':{'enabled':False}}, {'internet':False}):
            with patch('internet.HTTPSConnection') as connection:
                with self.assertRaisesRegex(ValueError,'off'):lookup('/online wiki Pi',config)
                connection.assert_not_called()

    def test_web_access_is_on_by_default(self):
        # Missing key, shorthand true and an object without "enabled" are
        # all on; the shipped settings.json turns it on explicitly too.
        for config in ({}, {'internet':True}, {'internet':{}}, {'internet':{'enabled':True}}, ENABLED):
            self.assertTrue(is_enabled(config), config)
        with patch('internet.get_json',return_value={'items':[]}):
            self.assertIn('No public-source results', lookup('/online github Pi', {}))
        shipped=json.loads(Path('settings.json').read_text())
        self.assertTrue(is_enabled(shipped), 'the stock settings.json enables web access')

    def test_explicit_query_only_is_url_encoded_and_cited(self):
        with patch('internet.get_json',return_value={'items':[{'full_name':'owner/repo','description':'<b>Pi audio</b>',
                                                              'html_url':'https://github.com/owner/repo'}]}) as fetch:
            answer=lookup('/online github raspberry pi & audio',ENABLED)
        host,path=fetch.call_args.args
        self.assertEqual(host,'api.github.com');self.assertIn('q=raspberry+pi+%26+audio',path)
        self.assertIn('https://github.com/owner/repo',answer)
        self.assertNotIn('<b>',answer);self.assertIn('not verified',answer)

    def test_wikipedia_search_and_explicit_introduction(self):
        with patch('internet.get_json',return_value={'query':{'search':[{'title':'Raspberry Pi','snippet':'A <span>computer</span>'}]}}):
            answer=lookup('/online wiki Raspberry Pi',ENABLED)
        self.assertIn('https://en.wikipedia.org/wiki/Raspberry_Pi',answer)
        self.assertNotIn('<span>',answer)
        with patch('internet.get_json',return_value={'query':{'pages':{'1':{'title':'Raspberry Pi','extract':'A small computer.'}}}}) as fetch:
            answer=lookup('/online-read Raspberry Pi',ENABLED)
        self.assertIn('A small computer.',answer);self.assertIn('reference data',answer)
        self.assertIn('titles=Raspberry+Pi',fetch.call_args.args[1])

    def test_bad_queries_and_hosts_cannot_start_arbitrary_requests(self):
        for command in ('/online', '/online other query', '/online wiki '+('x'*401), '/online-read', '/openurl https://example.com'):
            with self.subTest(command=command[:30]),patch('internet.get_json') as fetch:
                with self.assertRaises(ValueError):lookup(command,ENABLED)
                fetch.assert_not_called()
        with patch('internet.HTTPSConnection') as connection:
            for host,path in [('127.0.0.1','/'),('example.com','/'),('api.github.com','//evil.invalid')]:
                with self.assertRaises(ValueError):get_json(host,path)
            connection.assert_not_called()

    def test_malformed_source_shapes_fail_without_following_links(self):
        for data in ({}, {'items':None}, {'items':'not a list'}):
            with patch('internet.get_json',return_value=data),self.assertRaises(ValueError):
                lookup('/online github Pi',ENABLED)
        with patch('internet.get_json',return_value={'items':[{'html_url':'http://127.0.0.1/admin'}]}):
            self.assertIn('No public-source results',lookup('/online github Pi',ENABLED))

    def test_transport_caps_bytes_rejects_redirects_and_closes(self):
        for status,raw,expected in [(200,b'{"items":[]}',True),(302,b'',False),
                                    (200,b'x'*(MAX_BYTES+1),False),(200,b'not json',False),(200,b'[]',False)]:
            with self.subTest(status=status,length=len(raw)),patch('internet.HTTPSConnection') as factory:
                connection=factory.return_value;response=connection.getresponse.return_value
                response.status=status;response.getheader.return_value='identity';response.read.return_value=raw
                if expected:self.assertEqual(get_json('api.github.com','/search/repositories?q=Pi'),{'items':[]})
                else:
                    with self.assertRaises(ValueError):get_json('api.github.com','/search/repositories?q=Pi')
                self.assertEqual(connection.request.call_count,1)
                connection.close.assert_called()
                if status==200:response.read.assert_called_once_with(MAX_BYTES+1)

    def test_assistant_saves_only_explicit_lookup_result_and_not_model_generated_text(self):
        from assistant import Assistant
        with TemporaryDirectory() as folder:
            bot=Assistant(dict(ENABLED,models={},profiles={'Default':''}),Path(folder)/'assistant.db')
            with patch('internet.lookup',return_value='Cited results') as fetch,patch.object(bot,'load_engine') as load:
                route,answer=bot.ask('/online github Pi','owner','Local tools','Default')
            self.assertIn('Internet',route);self.assertEqual(answer,'Cited results')
            fetch.assert_called_once_with('/online github Pi',bot.cfg);load.assert_not_called()
            from memory import history
            self.assertEqual(history(bot.db,'owner'),[('/online github Pi','Cited results')])


    def test_dashboard_lookup_does_not_start_managed_model_runtime(self):
        import dashboard
        from types import SimpleNamespace
        import chat_model_setup
        name, tag = next(iter(chat_model_setup.MODELS.values()))
        bot = SimpleNamespace(ask=Mock(return_value=('Internet','Results')),db='unused',token_probability=None)
        handler=object.__new__(dashboard.Handler);handler.reply=lambda data:data
        cfg={'models':{name:'ollama:'+tag}}
        with patch.object(dashboard,'args',SimpleNamespace(preview=False),create=True), \
             patch.object(dashboard,'cfg',cfg,create=True),patch.object(dashboard,'bot',bot,create=True), \
             patch.object(dashboard,'timings',[],create=True),patch.object(dashboard,'history',return_value=[]), \
             patch('memory.history_page',return_value=dict(turns=[],before=None,has_more=False)), \
             patch('grove_ollama.ensure') as start:
            handler.dispatch(dict(action='ask',session='a',model=name,profile='Default',text='/online github Pi'))
        start.assert_not_called()


if __name__ == '__main__':
    unittest.main()
