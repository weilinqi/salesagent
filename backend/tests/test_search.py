import asyncio
import unittest
from unittest.mock import AsyncMock, patch
import httpx

from app.services.search import SearchUnavailable, _SEARCH_CACHE, search_batch, search_via_mcp


class SearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        _SEARCH_CACHE.clear()

    async def test_repeated_query_uses_cache(self):
        with patch('app.services.search.settings.MINIMAX_SEARCH_API_KEY', 'test-search-key'), \
             patch('app.services.search._search_once', new=AsyncMock(return_value=[{'title': '结果'}])) as search:
            first = await search_via_mcp('学而思 新东方 单课时价格', 3)
            second = await search_via_mcp('学而思 新东方 单课时价格', 3)
        self.assertEqual(first, second)
        self.assertEqual(search.await_count, 1)

    async def test_concurrent_identical_queries_share_one_request(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_search(*_args):
            started.set()
            await release.wait()
            return [{'title': '结果'}]

        with patch('app.services.search.settings.MINIMAX_SEARCH_API_KEY', 'test-search-key'), \
             patch('app.services.search._search_once', new=AsyncMock(side_effect=slow_search)) as search:
            first = asyncio.create_task(search_via_mcp('同一查询', 3))
            await started.wait()
            second = asyncio.create_task(search_via_mcp('同一查询', 3))
            await asyncio.sleep(0)
            release.set()
            self.assertEqual(await asyncio.gather(first, second), [[{'title': '结果'}]] * 2)
        self.assertEqual(search.await_count, 1)

    async def test_research_batch_reuses_one_http_client(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={'base_resp': {'status_code': 0}, 'organic': []})

        original_client = httpx.AsyncClient
        with patch('app.services.search.settings.MINIMAX_SEARCH_API_KEY', 'test-search-key'), \
             patch('app.services.search.httpx.AsyncClient', side_effect=lambda **kwargs: original_client(
                 transport=httpx.MockTransport(handler), **kwargs)) as client_factory:
            async with search_batch():
                await asyncio.gather(search_via_mcp('查询甲'), search_via_mcp('查询乙'))
        self.assertEqual(client_factory.call_count, 1)
        self.assertEqual(len(requests), 2)

    async def test_search_timeout_is_bounded_and_safe(self):
        with patch('app.services.search.settings.MINIMAX_SEARCH_API_KEY', 'test-search-key'), \
             patch('app.services.search._search_once', new=AsyncMock(side_effect=asyncio.TimeoutError())):
            with self.assertRaises(SearchUnavailable) as error:
                await search_via_mcp('测试超时查询', 3)
        self.assertIn('超时', str(error.exception))



if __name__ == '__main__':
    unittest.main()
