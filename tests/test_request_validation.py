"""Shared API schema, session identity and early HTTP rejection."""
from http.client import HTTPConnection
import json
import math
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from request_validation import RequestValidationError, validate_request, validate_session


class RequestValidation(unittest.TestCase):
    config = dict(models={'Local model':'local.grove'}, profiles={'Default':''})

    def check(self, action='history', **fields):
        return validate_request(dict(action=action, session='owner', **fields), self.config)

    def test_top_level_and_action_are_explicit(self):
        for request in ([], None, 'text', {}, {'action':[]}, {'action':'invented','session':'a'}):
            with self.subTest(request=request), self.assertRaises(RequestValidationError):
                validate_request(request)

    def test_session_identity_is_preserved_and_controls_rejected(self):
        self.assertEqual(validate_session('School work'), 'School work')
        self.assertEqual(validate_session(' name '), ' name ')
        for name in (None, [], '', '  ', 'x'*201, 'a\nb', '\x1b[2J', 'x\x9by'):
            with self.subTest(name=name), self.assertRaises(RequestValidationError) as caught:
                validate_session(name)
            self.assertEqual(caught.exception.field,'session')

    def test_required_fields_are_validated_before_handlers(self):
        for action in ('ask','listen','codeDraft','codeRevise','compare','restore','analysisJob','train'):
            with self.subTest(action=action), self.assertRaises(RequestValidationError):
                self.check(action)

    def test_strict_field_types_reject_boolean_integers_and_nonfinite_rate(self):
        for field, value in [('text', []), ('steps',True), ('steps','10'), ('steps',1.5),
                             ('modern','false'), ('rate',float('nan')), ('rate',float('inf')),
                             ('rate',True), ('data',[]), ('paths','app.py'), ('paths',[1]),
                             ('proposals',['x']*129), ('report','not an object')]:
            with self.subTest(field=field,value=value), self.assertRaises(RequestValidationError) as caught:
                self.check(**{field:value})
            self.assertEqual(caught.exception.field,field)

    def test_registered_selection_and_builtin_tools(self):
        for model in ('Local tools','Local model'):
            self.check('ask', model=model, profile='Default', text='hello')
        for model, profile in [('Missing','Default'), ('Local tools','Missing')]:
            with self.subTest(model=model,profile=profile), self.assertRaises(RequestValidationError):
                self.check('ask', model=model,profile=profile,text='hello')

    def test_inspection_object_lists_and_optional_fields_preserve_contract(self):
        request=self.check('codeExplain',model='Local model',report={'path':'app.py'},question='Why?')
        self.assertEqual(request['report'],{'path':'app.py'})
        self.check('codeDraftBatch',model='Local model',request='Build',paths=['app.py'],references=[])
        self.check('codeRecover',proposals=[])
        self.check('addTask',body='Read',due='')
        self.check('history',extra_future_field='ignored')

    def test_skill_actions_require_explicit_owner_fields_and_models(self):
        self.check('skillInfo')
        self.check('skillReview',skill='learned-example',decision='approve')
        self.check('skillSuggest',model='Local model')
        for action, fields in (('skillReview',{}),('skillReview',dict(skill=3,decision='approve')),('skillSuggest',{}),('skillSuggest',dict(model='Auto'))):
            with self.subTest(action=action,fields=fields),self.assertRaises(RequestValidationError):self.check(action,**fields)

    def test_http_errors_are_structured_and_do_not_reach_dispatch(self):
        import dashboard
        calls=[]
        class Handler(dashboard.Handler):
            def authorized(self): return True
            def dispatch(self,request):
                calls.append(request)
                return self.reply({'accepted':True})
            def log_message(self,*args): pass
        server=dashboard.BoundedHTTPServer(('127.0.0.1',0),Handler)
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            with patch.object(dashboard,'args',SimpleNamespace(preview=False),create=True), \
                 patch.object(dashboard,'cfg',self.config,create=True):
                for payload, field in [([], 'request'), ({'action':'unknown','session':'a'},'action'),
                                       ({'action':'history','session':'bad\nname'},'session'),
                                       ({'action':'ask','session':'a'},None),
                                       ({'action':'analysisJob','session':'a','job':[]},'job')]:
                    conn=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                    conn.request('POST','/api',json.dumps(payload),{'X-Pi':'1'})
                    response=conn.getresponse(); body=json.loads(response.read()); conn.close()
                    self.assertEqual(response.status,400)
                    self.assertEqual(body['code'],'invalid_request')
                    if field:self.assertEqual(body['field'],field)
                self.assertEqual(calls,[])
                conn=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                conn.request('POST','/api','{',{'X-Pi':'1'})
                response=conn.getresponse(); body=json.loads(response.read()); conn.close()
                self.assertEqual(response.status,400);self.assertEqual(body['field'],'request')
                conn=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                conn.request('POST','/api',json.dumps({'action':'clear','session':'owner'}),{'X-Pi':'1'})
                response=conn.getresponse(); response.read();conn.close()
                self.assertEqual(response.status,200); self.assertEqual(len(calls),1)
        finally:
            server.shutdown();server.server_close()


if __name__ == '__main__':
    unittest.main()
