"""REA MCP client/session layer: startup acknowledgment unlock, stdio JSON-RPC
round-trips against a fake REA MCP server, dashboard gate flow."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import rea_mcp
import rea_tools
from dashboard_coding import handle_coding

FAKE_SERVER = r'''
import json, sys
if '--version' in sys.argv:
    print(__import__('os').environ.get('FAKE_REA_VERSION', 'rea-agents 7.1.0'))
    raise SystemExit(0)
state = {'opened': 0}
def send(obj):
    sys.stdout.write(json.dumps(obj) + '\n')
    sys.stdout.flush()
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        msg = json.loads(line)
    except Exception:
        continue
    method = msg.get('method')
    mid = msg.get('id')
    params = msg.get('params') or {}
    if mid is None:
        continue
    if method == 'initialize':
        send({'jsonrpc': '2.0', 'id': mid, 'result': {
            'protocolVersion': '2025-06-18',
            'capabilities': {'tools': {}},
            'serverInfo': {'name': 'fake-rea', 'version': '7.1.0'}}})
    elif method == 'tools/list':
        send({'jsonrpc': '2.0', 'id': mid, 'result': {'tools': [
            {'name': 'open_binary', 'description': 'Open a binary session',
             'inputSchema': {'type': 'object', 'properties': {'path': {'type': 'string'}}}},
            {'name': 'session_count', 'description': 'Count opens',
             'inputSchema': {'type': 'object'}},
            {'name': 'boom', 'description': 'Always errors',
             'inputSchema': {'type': 'object'}},
            {'name': 'huge', 'description': 'Oversized result',
             'inputSchema': {'type': 'object'}},
            {'name': 'install_adb_package', 'description': 'Install APK on device',
             'inputSchema': {'type': 'object', 'properties': {'path': {'type': 'string'}}}},
        ]}})
    elif method == 'tools/call':
        name = params.get('name')
        args = params.get('arguments') or {}
        if name == 'open_binary':
            state['opened'] += 1
            send({'jsonrpc': '2.0', 'id': mid, 'result': {
                'content': [{'type': 'text', 'text': 'opened ' + str(args.get('path')) + ' #' + str(state['opened'])}]}})
        elif name == 'session_count':
            send({'jsonrpc': '2.0', 'id': mid, 'result': {'structuredContent': {'opened': state['opened']}}})
        elif name == 'install_adb_package':
            send({'jsonrpc': '2.0', 'id': mid, 'result': {
                'content': [{'type': 'text', 'text': 'installed ' + str(args.get('path'))}]}})
        elif name == 'boom':
            send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32000, 'message': 'fake failure'}})
        elif name == 'huge':
            send({'jsonrpc': '2.0', 'id': mid, 'result': {
                'content': [{'type': 'text', 'text': 'x' * 5000}]}})
        else:
            send({'jsonrpc': '2.0', 'id': mid, 'result': {
                'isError': True, 'content': [{'type': 'text', 'text': 'unknown tool'}]}})
    elif method == 'prompts/list':
        send({'jsonrpc': '2.0', 'id': mid, 'result': {'prompts': [
            {'name': 'triage', 'description': 'Triage a target',
             'arguments': [{'name': 'path'}]}]}})
    elif method == 'prompts/get':
        send({'jsonrpc': '2.0', 'id': mid, 'result': {
            'messages': [{'role': 'user', 'content': {'type': 'text', 'text': 'triage ' + str((params.get('arguments') or {}).get('path'))}}]}})
    elif method == 'resources/list':
        send({'jsonrpc': '2.0', 'id': mid, 'result': {'resources': [
            {'uri': 'rea://session', 'name': 'Session', 'mimeType': 'application/json'}]}})
    elif method == 'ping':
        send({'jsonrpc': '2.0', 'id': mid, 'result': {}})
    else:
        send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': 'method not found'}})
'''


class ReaMcpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._class_temp = TemporaryDirectory()
        cls.script = Path(cls._class_temp.name) / 'fake_rea_mcp.py'
        cls.script.write_text(FAKE_SERVER)

    @classmethod
    def tearDownClass(cls):
        cls._class_temp.cleanup()

    def setUp(self):
        rea_mcp.lock()
        patcher = patch.object(rea_tools, '_command',
                               return_value=[sys.executable, str(self.script)])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(rea_mcp.lock)

    def test_locked_until_unlocked(self):
        self.assertFalse(rea_mcp.status()['unlocked'])
        with self.assertRaises(ValueError):
            rea_mcp.call_tool('open_binary', {'path': 'x'})
        with self.assertRaises(ValueError):
            rea_mcp.list_tools()

    def test_startup_without_ack_stays_locked(self):
        with TemporaryDirectory() as folder:
            state = rea_mcp.startup({'chat_routing_root': folder})
            self.assertFalse(state['acknowledged'])
            self.assertFalse(state['unlocked'])
            with self.assertRaises(ValueError):
                rea_mcp.list_tools()

    def test_startup_unlocks_from_stored_acknowledgment(self):
        with TemporaryDirectory() as folder:
            rea_tools.acknowledge(Path(folder) / 'improvement')
            state = rea_mcp.startup({'chat_routing_root': folder})
            self.assertTrue(state['acknowledged'])
            self.assertTrue(state['unlocked'])
            # Server starts lazily on first use.
            self.assertFalse(state['running'])

    def test_session_tools_round_trip_with_state(self):
        rea_mcp.unlock()
        catalog = rea_mcp.list_tools()
        self.assertEqual([t['name'] for t in catalog['tools']],
                         ['open_binary', 'session_count', 'boom', 'huge', 'install_adb_package'])
        self.assertFalse(catalog['cached'])
        again = rea_mcp.list_tools()
        self.assertTrue(again['cached'])
        first = rea_mcp.call_tool('open_binary', {'path': 'a.bin'})
        self.assertEqual(first['result']['content'][0]['text'], 'opened a.bin #1')
        self.assertFalse(first['is_error'])
        second = rea_mcp.call_tool('open_binary', {'path': 'b.bin'})
        self.assertEqual(second['result']['content'][0]['text'], 'opened b.bin #2')
        count = rea_mcp.call_tool('session_count')
        self.assertEqual(count['result']['structuredContent'], {'opened': 2})
        status = rea_mcp.status()
        self.assertTrue(status['running'])
        self.assertEqual(status['protocol_version'], '2025-06-18')
        self.assertEqual(status['server_info']['name'], 'fake-rea')
        self.assertEqual(status['tool_count'], 5)

    def test_prompts_and_resources_discovery(self):
        rea_mcp.unlock()
        prompts = rea_mcp.list_prompts()
        self.assertEqual(prompts['prompts'][0]['name'], 'triage')
        self.assertEqual(prompts['prompts'][0]['arguments'], ['path'])
        got = rea_mcp.get_prompt('triage', {'path': 'x.bin'})
        self.assertIn('triage x.bin', got['result']['messages'][0]['content']['text'])
        resources = rea_mcp.list_resources()
        self.assertEqual(resources['resources'][0]['uri'], 'rea://session')

    def test_installer_tool_requires_explicit_confirmation(self):
        rea_mcp.unlock()
        with self.assertRaisesRegex(ValueError, 'explicit owner confirmation'):
            rea_mcp.call_tool('install_adb_package', {'path': 'app.apk'})
        result = rea_mcp.call_tool('install_adb_package', {'path': 'app.apk'},
                                   installer_confirmed=True)
        self.assertIn('installed app.apk', result['result']['content'][0]['text'])
        catalog = rea_mcp.list_tools()
        entry = [t for t in catalog['tools'] if t['name'] == 'install_adb_package'][0]
        self.assertTrue(entry.get('installer_class'))

    def test_tool_error_surfaces_as_value_error(self):
        rea_mcp.unlock()
        with self.assertRaisesRegex(ValueError, 'fake failure'):
            rea_mcp.call_tool('boom')

    def test_bad_arguments_and_timeout_rejected(self):
        rea_mcp.unlock()
        with self.assertRaises(ValueError):
            rea_mcp.call_tool('open_binary', 'not-an-object')  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            rea_mcp.call_tool('bad name!', {})
        with self.assertRaises(ValueError):
            rea_mcp.call_tool('open_binary', {'x': 'y' * 300000})
        with self.assertRaises(ValueError):
            rea_mcp.call_tool('open_binary', {}, timeout=5)

    def test_oversized_result_rejected(self):
        rea_mcp.unlock()
        with patch.object(rea_mcp, 'MAX_MESSAGE_BYTES', 2048):
            with self.assertRaisesRegex(ValueError, 'exceeded'):
                rea_mcp.call_tool('huge')

    def test_lock_stops_session(self):
        rea_mcp.unlock()
        rea_mcp.list_tools()
        self.assertTrue(rea_mcp.status()['running'])
        rea_mcp.lock()
        self.assertFalse(rea_mcp.status()['running'])
        self.assertFalse(rea_mcp.status()['unlocked'])
        with self.assertRaises(ValueError):
            rea_mcp.call_tool('session_count')

    def test_version_mismatch_fails_closed(self):
        rea_mcp.unlock()
        with patch.dict('os.environ', {'FAKE_REA_VERSION': 'rea-agents 9.9.9'}):
            with self.assertRaisesRegex(ValueError, 'version mismatch'):
                rea_mcp.list_tools()
        self.assertFalse(rea_mcp.status()['running'])

    def test_dashboard_gate_flow(self):
        with TemporaryDirectory() as folder:
            bot = SimpleNamespace(cfg={'chat_routing_root': folder})

            def call(extra):
                return handle_coding({'session': 'mcp-test', **extra},
                                     code_workspace=folder, bot=bot, preview=False)

            status = call({'action': 'reaMcpStatus'})
            self.assertFalse(status['unlocked'])
            self.assertFalse(status['gated']['acknowledged'])
            with self.assertRaises(ValueError):
                call({'action': 'reaMcpCall', 'tool': 'open_binary', 'arguments': {'path': 'x'}})
            acked = call({'action': 'reaAcknowledge', 'acknowledge': True})
            self.assertTrue(acked['gated']['acknowledged'])
            self.assertTrue(acked['mcp']['unlocked'])
            catalog = call({'action': 'reaMcpTools'})
            self.assertIn('open_binary', [t['name'] for t in catalog['tools']])
            result = call({'action': 'reaMcpCall', 'tool': 'open_binary',
                           'arguments': {'path': 'app.bin'}})
            self.assertEqual(result['result']['content'][0]['text'], 'opened app.bin #1')
            revoked = call({'action': 'reaRevokeAck'})
            self.assertFalse(revoked['mcp']['unlocked'])
            self.assertFalse(revoked['mcp']['running'])
            with self.assertRaises(ValueError):
                call({'action': 'reaMcpCall', 'tool': 'session_count'})


class ReaLauncherShim(unittest.TestCase):
    def _shim(self, folder, with_target=True):
        folder = Path(folder)
        target = folder / 'node_modules' / 'rea-agents' / 'dist' / 'cli.mjs'
        if with_target:
            target.parent.mkdir(parents=True)
            target.write_text('// fake rea launcher\n')
        shim = folder / 'rea.cmd'
        shim.write_text('@ECHO off\r\n"%~dp0\\node.exe" "%~dp0\\node_modules\\rea-agents\\dist\\cli.mjs" %*\r\n')
        return shim, target

    def test_cmd_shim_resolves_to_its_node_launcher_without_a_shell(self):
        with TemporaryDirectory() as folder:
            shim, target = self._shim(folder)
            with patch.dict(os.environ, {'GROVE_REA_CLI': str(shim)}):
                self.assertTrue(rea_tools.availability()['available'])
                command = rea_tools._command()
            self.assertTrue(Path(command[0]).name.startswith('node'))
            self.assertEqual(Path(command[1]), target)

    def test_unresolvable_shim_points_at_the_mjs_instead(self):
        with TemporaryDirectory() as folder:
            shim, _ = self._shim(folder, with_target=False)
            with patch.dict(os.environ, {'GROVE_REA_CLI': str(shim)}):
                state = rea_tools.availability()
            self.assertFalse(state['available'])
            self.assertIn('.mjs', state['detail'])

    def test_unset_env_detail_names_the_enable_rea_switch(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {'GROVE_REA_CLI': ''}):
            state = rea_tools.availability(Path(folder) / 'gate')
        self.assertFalse(state['available'])
        self.assertIn('Enable REA', state['detail'])
        self.assertIn('7.1.0', state['detail'])


if __name__ == '__main__':
    unittest.main()
