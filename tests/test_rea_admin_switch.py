"""The Enable REA administrator switch (Conversation settings).

Toggling it on is the owner's explicit setup action: it reuses an existing
version-correct launcher or installs the pinned rea-agents per-user into
Grove's private gate folder. Toggling it off blocks REA even when an
environment launcher exists. The legal acknowledgment stays a separate gate.
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import rea_tools


class ReaAdminSwitch(unittest.TestCase):
    def setUp(self):
        self._folder = TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.gate = Path(self._folder.name) / 'improvement'

    def _launcher(self, name='rea.mjs'):
        path = Path(self._folder.name) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('// fake rea launcher\n')
        return path

    def test_never_toggled_is_unsaved_and_unavailable_without_env(self):
        with patch.dict(os.environ, {'GROVE_REA_CLI': ''}):
            admin = rea_tools.admin_status(self.gate)
            state = rea_tools.availability(self.gate)
        self.assertFalse(admin['enabled'])
        self.assertFalse(admin['saved'])
        self.assertFalse(state['available'])
        self.assertIn('Enable REA', state['detail'])

    def test_env_launcher_honored_when_never_toggled(self):
        launcher = self._launcher()
        with patch.dict(os.environ, {'GROVE_REA_CLI': str(launcher)}):
            self.assertTrue(rea_tools.availability(self.gate)['available'])

    def test_switching_off_blocks_even_a_configured_env_launcher(self):
        launcher = self._launcher()
        rea_tools.administer(self.gate, enabled=False)
        with patch.dict(os.environ, {'GROVE_REA_CLI': str(launcher)}):
            state = rea_tools.availability(self.gate)
            self.assertFalse(state['available'])
            self.assertIn('switched off', state['detail'])
            with self.assertRaises(ValueError):
                rea_tools._command(self.gate)
        admin = rea_tools.admin_status(self.gate)
        self.assertTrue(admin['saved'])
        self.assertFalse(admin['enabled'])

    def test_enable_reuses_existing_env_launcher_without_installing(self):
        launcher = self._launcher()
        with patch.dict(os.environ, {'GROVE_REA_CLI': str(launcher)}), \
                patch.object(rea_tools, '_launcher_problem', return_value=None), \
                patch.object(rea_tools, '_install_managed',
                             side_effect=AssertionError('must not install')):
            result = rea_tools.administer(self.gate, enabled=True)
        self.assertTrue(result['enabled'])
        admin = rea_tools.admin_status(self.gate)
        self.assertTrue(admin['enabled'])
        self.assertEqual(admin['launcher'], str(launcher))
        with patch.dict(os.environ, {'GROVE_REA_CLI': ''}):
            self.assertTrue(rea_tools.availability(self.gate)['available'])

    def test_enable_installs_pinned_package_into_private_folder(self):
        fake = (self.gate / 'rea-runtime' / rea_tools.VERSION / 'node_modules'
                / 'rea-agents' / 'scripts' / 'rea.mjs')
        fake.parent.mkdir(parents=True)
        fake.write_text('// fake rea launcher\n')
        seen = {}

        def fake_install(prefix):
            seen['prefix'] = Path(prefix)
            return fake

        with patch.dict(os.environ, {'GROVE_REA_CLI': ''}), \
                patch.object(rea_tools, '_launcher_problem', return_value=None), \
                patch.object(rea_tools, '_install_managed', side_effect=fake_install):
            result = rea_tools.administer(self.gate, enabled=True)
        self.assertTrue(result['enabled'])
        self.assertEqual(seen['prefix'], self.gate / 'rea-runtime' / rea_tools.VERSION)
        self.assertEqual(rea_tools.admin_status(self.gate)['launcher'], str(fake))
        with patch.dict(os.environ, {'GROVE_REA_CLI': ''}):
            self.assertTrue(rea_tools.availability(self.gate)['available'])

    def test_enable_refuses_to_save_when_install_fails_version_check(self):
        fake = self._launcher('installed.mjs')
        reason = 'REA requires Node.js 22.x (>=22.23.4); this process runs Node.js 22.22.3.'
        with patch.dict(os.environ, {'GROVE_REA_CLI': ''}), \
                patch.object(rea_tools, '_launcher_problem', return_value=reason), \
                patch.object(rea_tools, '_install_managed', return_value=fake):
            with self.assertRaises(ValueError) as caught:
                rea_tools.administer(self.gate, enabled=True)
        self.assertIn(reason, str(caught.exception))
        self.assertIn('22.23.4', str(caught.exception))
        self.assertFalse(rea_tools.admin_status(self.gate)['saved'])

    def test_enable_propagates_install_failure_and_saves_nothing(self):
        with patch.dict(os.environ, {'GROVE_REA_CLI': ''}), \
                patch.object(rea_tools, '_install_managed',
                             side_effect=ValueError('npm exit 1')):
            with self.assertRaises(ValueError):
                rea_tools.administer(self.gate, enabled=True)
        self.assertFalse(rea_tools.admin_status(self.gate)['saved'])

    def test_saved_switch_launcher_wins_over_stale_env(self):
        first = self._launcher('first.mjs')
        second = self._launcher('second.mjs')
        with patch.dict(os.environ, {'GROVE_REA_CLI': str(first)}), \
                patch.object(rea_tools, '_launcher_problem', return_value=None):
            rea_tools.administer(self.gate, enabled=True)
        with patch.dict(os.environ, {'GROVE_REA_CLI': str(second)}):
            self.assertEqual(rea_tools._configured_executable(self.gate), str(first))

    def test_disabling_keeps_launcher_for_reenable_but_blocks_use(self):
        launcher = self._launcher()
        with patch.dict(os.environ, {'GROVE_REA_CLI': str(launcher)}), \
                patch.object(rea_tools, '_launcher_problem', return_value=None):
            rea_tools.administer(self.gate, enabled=True)
            rea_tools.administer(self.gate, enabled=False)
        admin = rea_tools.admin_status(self.gate)
        self.assertFalse(admin['enabled'])
        self.assertEqual(admin['launcher'], str(launcher))
        with patch.dict(os.environ, {'GROVE_REA_CLI': ''}):
            self.assertFalse(rea_tools.availability(self.gate)['available'])
        # Re-enabling reuses the saved launcher; no reinstall.
        with patch.dict(os.environ, {'GROVE_REA_CLI': ''}), \
                patch.object(rea_tools, '_launcher_problem', return_value=None), \
                patch.object(rea_tools, '_install_managed',
                             side_effect=AssertionError('must not install')):
            result = rea_tools.administer(self.gate, enabled=True)
        self.assertTrue(result['enabled'])


class ReaAdministerAction(unittest.TestCase):
    def setUp(self):
        self._folder = TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.data_root = Path(self._folder.name) / 'data'
        self.bot = SimpleNamespace(cfg={'chat_routing_root': str(self.data_root)})
        self.gate = self.data_root / 'improvement'

    def _call(self, action, **extra):
        from dashboard_coding import handle_coding
        req = {'session': 'admin-test', 'action': action}
        req.update(extra)
        return handle_coding(req, code_workspace=None, bot=self.bot, preview=False)

    def test_handler_enables_without_a_coding_workspace(self):
        launcher = Path(self._folder.name) / 'rea.mjs'
        launcher.write_text('// fake rea launcher\n')
        with patch.dict(os.environ, {'GROVE_REA_CLI': str(launcher)}), \
                patch.object(rea_tools, '_launcher_problem', return_value=None):
            result = self._call('reaAdminister', enabled=True)
        self.assertTrue(result['admin']['enabled'])
        self.assertTrue(result['rea']['available'])
        self.assertTrue(self.gate.is_dir())

    def test_handler_never_runs_in_shared_preview(self):
        from dashboard_coding import handle_coding
        with patch.object(rea_tools, '_install_managed',
                          side_effect=AssertionError('install attempted in preview')):
            with self.assertRaises(ValueError):
                handle_coding({'session': 'admin-test', 'action': 'reaAdminister',
                               'enabled': True},
                              code_workspace=None, bot=self.bot, preview=True)
        self.assertFalse(rea_tools.admin_status(self.gate)['saved'])

    def test_workspace_actions_still_require_a_workspace(self):
        with self.assertRaises(ValueError):
            self._call('codeInfo')

    def test_mcp_status_reports_admin_state_without_a_workspace(self):
        result = self._call('reaMcpStatus')
        self.assertFalse(result['admin']['saved'])
        result = self._call('reaAdminister', enabled=False)
        self.assertTrue(result['admin']['saved'])
        self.assertFalse(result['admin']['enabled'])
        result = self._call('reaMcpStatus')
        self.assertTrue(result['admin']['saved'])
        self.assertFalse(result['admin']['enabled'])


class ReaAdminStartupAndValidation(unittest.TestCase):
    def test_startup_honors_a_switched_off_administrator(self):
        import rea_mcp
        with TemporaryDirectory() as folder:
            gate = Path(folder) / 'improvement'
            rea_tools.acknowledge(gate)
            rea_tools.administer(gate, enabled=False)
            try:
                result = rea_mcp.startup(cfg={'chat_routing_root': folder})
                self.assertTrue(result['acknowledged'])
                self.assertFalse(result['unlocked'])
            finally:
                rea_mcp.lock()

    def test_request_validation_requires_enabled_bool(self):
        from request_validation import RequestValidationError, validate_request
        validate_request({'session': 's', 'action': 'reaAdminister', 'enabled': True})
        with self.assertRaises(RequestValidationError):
            validate_request({'session': 's', 'action': 'reaAdminister'})
        with self.assertRaises(RequestValidationError):
            validate_request({'session': 's', 'action': 'reaAdminister', 'enabled': 'yes'})


if __name__ == '__main__':
    unittest.main()
