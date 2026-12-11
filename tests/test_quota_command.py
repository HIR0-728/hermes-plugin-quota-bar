import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

PKG = Path(__file__).resolve().parents[1] / '__init__.py'


def load_pkg():
    spec = importlib.util.spec_from_file_location('quota_bar_pkg', PKG)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def provider(pid, name, windows=(), error=None):
    return {'id': pid, 'name': name, 'plan': None, 'error': error, 'windows': list(windows)}


def win(label, used, scope='account', reset='2026-12-10T04:00:00+00:00'):
    kind = 'week' if 'week' in label.lower() else 'session'
    return {'label': label, 'used': used, 'reset': reset, 'kind': kind, 'scope': scope}


class FakeCtx:
    def __init__(self):
        self.commands = {}
        self.rpcs = {}

    def register_rpc(self, name, handler):
        self.rpcs[name] = handler

    def register_command(self, name, handler, description='', args_hint=''):
        self.commands[name] = (handler, description, args_hint)


class QuotaCommandTest(unittest.TestCase):
    def setUp(self):
        sys.modules.pop('quota_bar_plugin_api', None)  # fresh cache per test
        self.pkg = load_pkg()
        self.api = self.pkg._api()

    def run_cmd(self, reads, args=''):
        def fake_read(pid, name):
            return reads[pid]
        with patch.object(self.api, '_read', side_effect=fake_read) as read, \
                patch.object(self.api, '_profile_name', return_value='default'):
            ctx = FakeCtx()
            self.pkg.register(ctx)
            handler, description, _ = ctx.commands['quota']
            self.assertTrue(description)
            return handler(args), read

    def test_shows_weekly_used_percent_of_both_providers_on_one_line(self):
        out, _ = self.run_cmd({
            'anthropic': provider('anthropic', 'Claude', [
                win('Current session', 14), win('Sonnet week', 90, scope='model'), win('Current week', 7.4)]),
            'openai-codex': provider('openai-codex', 'ChatGPT / Codex', [win('Weekly', 54)]),
        })
        first = out.splitlines()[0]
        self.assertIn('Claude 7%', first)  # account-wide week, not the model-scoped one
        self.assertIn('GPT 54%', first)
        self.assertIn('default', first)
        self.assertIn('リセット', out)

    def test_marks_high_usage_and_reports_unavailable_provider(self):
        out, _ = self.run_cmd({
            'anthropic': provider('anthropic', 'Claude', [win('Current week', 91)]),
            'openai-codex': provider('openai-codex', 'ChatGPT / Codex', error='not signed in'),
        })
        first = out.splitlines()[0]
        self.assertIn('Claude 91%!', first)
        self.assertIn('GPT —', first)
        self.assertIn('not signed in', out)

    def test_uses_cache_unless_refresh_is_passed(self):
        reads = {'anthropic': provider('anthropic', 'Claude', [win('Current week', 1)]),
                 'openai-codex': provider('openai-codex', 'ChatGPT / Codex', [win('Weekly', 2)])}
        with patch.object(self.api, '_read', side_effect=lambda pid, name: reads[pid]) as read, \
                patch.object(self.api, '_profile_name', return_value='default'):
            ctx = FakeCtx()
            self.pkg.register(ctx)
            handler = ctx.commands['quota'][0]
            handler('')
            handler('')
            self.assertEqual(read.call_count, 2)
            handler('refresh')
            self.assertEqual(read.call_count, 4)

    def test_registers_a_read_rpc_for_the_desktop_chip(self):
        ctx = FakeCtx()
        self.pkg.register(ctx)
        self.assertIs(ctx.rpcs['read'], self.api.rpc_read)

    def test_registers_without_rpc_support_on_older_hermes(self):
        class OldCtx:
            commands = {}

            def register_command(self, name, handler, description='', args_hint=''):
                self.commands[name] = handler

        ctx = OldCtx()
        self.pkg.register(ctx)
        self.assertIn('quota', ctx.commands)


if __name__ == '__main__':
    unittest.main()
