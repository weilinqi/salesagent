import unittest
from types import SimpleNamespace
from unittest.mock import patch
import httpx
from app.services.search import _QUOTA_COOLDOWNS, _SEARCH_CACHE, search_via_mcp, SearchUnavailable

class MiniMaxSearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        _SEARCH_CACHE.clear()
        _QUOTA_COOLDOWNS.clear()

    async def run_search(self, payload=None, status=200, key='test-key'):
        self.requests = []
        def handler(request):
            self.requests.append(request)
            return httpx.Response(status, json=payload)
        original = httpx.AsyncClient
        settings = SimpleNamespace(MINIMAX_SEARCH_API_KEY=key, MINIMAX_API_KEY='', MINIMAX_API_HOST='https://api.minimaxi.com', MINIMAX_USE_PROXY=False)
        with patch('app.services.search.settings', settings), patch('app.services.search.httpx.AsyncClient', side_effect=lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)):
            return await search_via_mcp('示例公司', 1)

    async def test_official_request_and_result_mapping(self):
        result = await self.run_search({'base_resp':{'status_code':0},'organic':[{'title':'官网','link':'https://example.com','snippet':'简介','date':'2026-11-05'},{'title':'second','link':'https://example.org'}]})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['url'], 'https://example.com')
        self.assertEqual(self.requests[0].url.path, '/v1/coding_plan/search')
        self.assertEqual(self.requests[0].headers['Authorization'], 'Bearer test-key')
        self.assertIn(b'"q"', self.requests[0].content)

    async def test_api_failure_is_not_empty_success(self):
        with self.assertRaises(SearchUnavailable):
            await self.run_search({'base_resp':{'status_code':1004,'status_msg':'sensitive provider error'}})

    async def test_http_failure_is_sanitized(self):
        with self.assertRaises(SearchUnavailable) as caught:
            await self.run_search({}, 401)
        self.assertNotIn('test-key', str(caught.exception))

    async def test_missing_key_makes_no_request(self):
        with self.assertRaises(SearchUnavailable):
            await self.run_search({}, key='')
        self.assertEqual(self.requests, [])

    async def test_unsafe_links_are_filtered(self):
        result = await self.run_search({'base_resp':{'status_code':0},'organic':[{'link':'javascript:alert(1)'}]})
        self.assertEqual(result, [])

    async def test_quota_failure_uses_next_key_and_stops_after_success(self):
        seen = []
        def handler(request):
            seen.append(request.headers['Authorization'])
            return httpx.Response(200, json={'base_resp':{'status_code':2067 if len(seen)==1 else 0}, 'organic':[{'title':'结果','link':'https://example.org','snippet':'资料'}]})
        original = httpx.AsyncClient
        config = SimpleNamespace(MINIMAX_SEARCH_API_KEY='',MINIMAX_API_KEY='primary',MINIMAX_FALLBACK_API_KEY='backup',MINIMAX_TERTIARY_API_KEY='third',MINIMAX_API_HOST='https://api.minimaxi.com',MINIMAX_USE_PROXY=False)
        with patch('app.services.search.settings',config), patch('app.services.search.httpx.AsyncClient',side_effect=lambda **kwargs: original(transport=httpx.MockTransport(handler),**kwargs)):
            result = await search_via_mcp('学校')
        self.assertEqual(seen, ['Bearer primary','Bearer backup'])
        self.assertEqual(len(result),1)


    async def test_quota_cooldown_skips_failed_key_and_rechecks_after_expiry(self):
        from app.services.search import _search_minimax_keys, _key_fingerprint
        requests = []
        def handler(request):
            key = request.headers['Authorization']
            requests.append(key)
            code = 2067 if key == 'Bearer quota-key' else 0
            return httpx.Response(200, json={'base_resp': {'status_code': code}, 'organic': []})
        original = httpx.AsyncClient
        config = SimpleNamespace(MINIMAX_API_HOST='https://api.minimaxi.com', MINIMAX_USE_PROXY=False)
        with patch('app.services.search.settings', config), patch(
                'app.services.search.httpx.AsyncClient',
                side_effect=lambda **kw: original(transport=httpx.MockTransport(handler), **kw)):
            await _search_minimax_keys('first', 5, ['quota-key', 'working-key'])
            await _search_minimax_keys('second', 5, ['quota-key', 'working-key'])
            self.assertEqual(requests, ['Bearer quota-key', 'Bearer working-key', 'Bearer working-key'])
            _QUOTA_COOLDOWNS[_key_fingerprint('quota-key')] = 0
            await _search_minimax_keys('third', 5, ['quota-key', 'working-key'])
            self.assertEqual(requests[-2:], ['Bearer quota-key', 'Bearer working-key'])
        self.assertNotIn('quota-key', repr(_QUOTA_COOLDOWNS))

if __name__ == '__main__': unittest.main()
