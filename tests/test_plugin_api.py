import contextvars
import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from agent.account_usage import AccountUsageSnapshot, AccountUsageWindow

API = Path(__file__).resolve().parents[1] / 'dashboard' / 'plugin_api.py'
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def load_api():
    spec = importlib.util.spec_from_file_location('quota_bar_api', API)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def client_for(api):
    app = FastAPI()
    app.include_router(api.router)
    return TestClient(app)


def no_profile_login(api):
    """Legacy path: no Claude Code provider installed and no profile Codex credential resolved."""
    return (patch.object(api, '_directsdk_installed', return_value=False),
            patch('hermes_cli.runtime_provider.resolve_runtime_provider', return_value={'api_key': ''}))


CLAUDE = AccountUsageSnapshot('anthropic', 'test', NOW, plan='Max', windows=(
    AccountUsageWindow('Current session', 14, NOW),
    AccountUsageWindow('Current week', 28, NOW),
    AccountUsageWindow('Sonnet week', 80, NOW, scope='model'),
), raw={'secret': 'never exposed'})

CODEX = AccountUsageSnapshot('openai-codex', 'test', NOW, plan='Plus', windows=(
    AccountUsageWindow('Weekly', 54, NOW),
), raw={'email': 'never exposed', 'additional_rate_limits': [
    {'limit_name': 'Codex Spark', 'rate_limit': {
        'primary_window': {'used_percent': 10, 'limit_window_seconds': 18000, 'reset_at': 1796394712},
        'secondary_window': {'used_percent': 30, 'limit_window_seconds': 604800, 'reset_at': 1796394712},
    }},
]})


class QuotaApiTest(unittest.TestCase):
    def test_reports_every_window_per_provider_without_private_fields(self):
        api = load_api()
        snaps = {'anthropic': CLAUDE, 'openai-codex': CODEX}
        a, b = no_profile_login(api)
        with a, b, patch.object(api, 'fetch_account_usage', side_effect=lambda p, *, read_only: snaps[p]):
            body = client_for(api).get('/quota').json()

        claude, openai = body['providers']
        self.assertEqual((claude['id'], claude['name'], claude['plan'], claude['error']), ('anthropic', 'Claude', 'Max', None))
        self.assertEqual(claude['windows'], [
            {'label': 'Current session', 'used': 14.0, 'reset': NOW.isoformat(), 'kind': 'session', 'scope': 'account'},
            {'label': 'Current week', 'used': 28.0, 'reset': NOW.isoformat(), 'kind': 'week', 'scope': 'account'},
            {'label': 'Sonnet week', 'used': 80.0, 'reset': NOW.isoformat(), 'kind': 'week', 'scope': 'model'},
        ])
        self.assertEqual(openai['name'], 'ChatGPT / Codex')
        self.assertEqual([(w['label'], w['used'], w['kind'], w['scope']) for w in openai['windows']], [
            ('Weekly', 54.0, 'week', 'account'),
            ('Codex Spark · 5h', 10.0, 'session', 'model'),
            ('Codex Spark · Weekly', 30.0, 'week', 'model'),
        ])
        self.assertNotIn('never exposed', str(body))

    def test_missing_or_failed_login_is_reported_per_provider(self):
        api = load_api()
        def fetch(provider, *, read_only):
            if provider == 'anthropic':
                return None
            raise RuntimeError('boom')
        a, b = no_profile_login(api)
        with a, b, patch.object(api, 'fetch_account_usage', side_effect=fetch):
            claude, openai = client_for(api).get('/quota').json()['providers']
        self.assertEqual((claude['windows'], claude['error']), ([], 'not signed in'))
        self.assertEqual((openai['windows'], openai['error']), ([], 'boom'))

    def test_caches_reads_until_refresh_is_requested(self):
        api = load_api()
        a, b = no_profile_login(api)
        with a, b, patch.object(api, 'fetch_account_usage', return_value=CLAUDE) as fetch:
            client = client_for(api)
            client.get('/quota')
            client.get('/quota')
            self.assertEqual(fetch.call_count, 2)
            client.get('/quota?refresh=true')
            self.assertEqual(fetch.call_count, 4)
        self.assertTrue(all(c.kwargs == {'read_only': True} for c in fetch.call_args_list))

    def test_claude_uses_the_profiles_own_claude_code_login_without_falling_back(self):
        api = load_api()
        calls = []
        def fetch(provider, **kw):
            calls.append(provider)
            return None if provider == api.DIRECTSDK else CLAUDE
        with patch.object(api, '_directsdk_installed', return_value=True), \
                patch.object(api, 'fetch_account_usage', side_effect=fetch):
            entry = api._read('anthropic', 'Claude')
        self.assertEqual(calls, [api.DIRECTSDK])  # core's `anthropic` (another account) is never asked
        self.assertEqual((entry['windows'], entry['error']), ([], 'not signed in'))

    def test_codex_uses_the_credential_the_agent_runs_on_and_never_leaks_it(self):
        api = load_api()
        creds = {'api_key': 'tok-profile-own', 'base_url': 'https://example.invalid'}
        with patch.object(api, '_directsdk_installed', return_value=False), \
                patch('hermes_cli.runtime_provider.resolve_runtime_provider', return_value=creds), \
                patch.object(api, 'fetch_account_usage', return_value=CODEX) as fetch:
            entry = api._read('openai-codex', 'ChatGPT / Codex')
        fetch.assert_called_once_with('openai-codex', api_key='tok-profile-own',
                                      base_url='https://example.invalid', read_only=True)
        self.assertNotIn('tok-profile-own', str(entry))

    def test_codex_resolver_failure_is_reported_not_guessed(self):
        api = load_api()
        with patch.object(api, '_directsdk_installed', return_value=False), \
                patch('hermes_cli.runtime_provider.resolve_runtime_provider', side_effect=RuntimeError('no login')), \
                patch.object(api, 'fetch_account_usage') as fetch:
            entry = api._read('openai-codex', 'ChatGPT / Codex')
        fetch.assert_not_called()
        self.assertEqual(entry['error'], 'no login')

    def test_reports_which_profile_it_belongs_to(self):
        api = load_api()
        a, b = no_profile_login(api)
        with a, b, patch.object(api, 'fetch_account_usage', return_value=CLAUDE), \
                patch.object(api, '_profile_name', return_value='work-atarayo'):
            self.assertEqual(client_for(api).get('/quota').json()['profile'], 'work-atarayo')

    def test_cache_is_kept_per_profile(self):
        """One gateway serves every profile; a cached body must never leak into another profile's view."""
        api = load_api()
        a, b = no_profile_login(api)
        with a, b, patch.object(api, 'fetch_account_usage', return_value=CLAUDE) as fetch:
            with patch.object(api, '_profile_name', return_value='work-atarayo'):
                first = api.snapshot()
                again = api.snapshot()
            with patch.object(api, '_profile_name', return_value='default'):
                other = api.snapshot()
        self.assertEqual((first['profile'], other['profile']), ('work-atarayo', 'default'))
        self.assertIs(first, again)
        self.assertEqual(fetch.call_count, 4)  # 2 providers x (work-atarayo once + default once)

    def test_rpc_returns_the_snapshot_and_honours_refresh(self):
        api = load_api()
        with patch.object(api, 'snapshot', return_value={'profile': 'p'}) as snap:
            self.assertEqual(api.rpc_read({}), {'profile': 'p'})
            api.rpc_read({'refresh': True}, session_id='s')
        self.assertEqual([c.args for c in snap.call_args_list], [(False,), (True,)])

    def test_providers_are_read_inside_the_callers_context(self):
        """Profile secrets are bound in a ContextVar; a bare worker thread would not see them."""
        api = load_api()
        scope: contextvars.ContextVar[str | None] = contextvars.ContextVar('profile_scope', default=None)
        seen = {}

        def read(provider, name):
            seen[provider] = scope.get()
            return {'id': provider, 'name': name, 'plan': None, 'error': None, 'windows': []}

        scope.set('this-profile')
        with patch.object(api, '_read', side_effect=read):
            api.snapshot(refresh=True)
        self.assertEqual(seen, {'anthropic': 'this-profile', 'openai-codex': 'this-profile'})


if __name__ == '__main__':
    unittest.main()
