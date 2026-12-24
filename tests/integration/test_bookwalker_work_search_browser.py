"""Artificial public search documents, including the real HTTP-404 empty shape."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlencode

import pytest
from playwright.async_api import Route

from screenshot_crawler.registration.observation import ObservationUnavailable
from screenshot_crawler.site_adapters.bookwalker import work_search as search

pytestmark = pytest.mark.asyncio(loop_scope='module')
PRODUCT = 'https://bookwalker.jp/de00000000-0000-4000-8000-000000000001/'
SERIES = 'https://bookwalker.jp/series/900/list/'


@pytest.fixture
def upstream(monkeypatch):
    state = {'body': '', 'status': 200, 'requests': []}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(state['status'])
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            if state['status'] == 302:
                self.send_header('Location', 'https://foreign.invalid/reader')
            self.end_headers()
            self.wfile.write(state['body'].encode('utf-8'))

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    fetch = Route.fetch

    async def local(route, **kwargs):
        state['requests'].append((route.request.method, route.request.url))
        assert kwargs['max_redirects'] == 0
        return await fetch(route, url=f'http://127.0.0.1:{server.server_port}/', **kwargs)

    monkeypatch.setattr(Route, 'fetch', local)
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def card(number=1, *, url=PRODUCT):
    return f'''<article class="t-c-tile-card">
      <a class="t-o-heading-book-title__link" href="{url}">Synthetic {number}（Test Label）</a>
      <div class="t-c-tile-card__info --author">著：Test Writer</div>
      <div class="t-c-tile-card__info --label">Test Label</div>
      <span class="t-o-genre-label">マンガ</span>
      <a href="{PRODUCT}?sample=1">試し読み</a>
    </article>'''


@pytest.mark.parametrize('mode', ['ok', 'partial', 'limit', 'zero', 'unknown', 'bad_count',
                                  'bad_url', 'duplicate', 'redirect', 'server_error'])
async def test_search_static_identity_completeness_and_empty_results(browser_page, upstream, mode):
    title = 'Synthetic Work'
    url = 'https://bookwalker.jp/search/?' + urlencode({'word': title})
    count = 25 if mode == 'limit' else 2 if mode == 'duplicate' else 1
    total = 30 if mode == 'partial' else count
    cards = ''.join(card(n, url=PRODUCT if mode == 'duplicate' else
                         f'https://bookwalker.jp/de00000000-0000-4000-8000-{n:012d}/')
                    for n in range(1, count + 1))
    if mode == 'bad_url':
        cards = card(url=PRODUCT + '?sample=1')
    totals = f'<div class="t-c-list-main-total">1 ～ {count}件目/全{total}件</div>'
    upstream['body'] = totals * 2 + f'<section class="t-c-list-main">{cards}</section>'
    upstream['body'] += '<a href="https://bookwalker.jp/series/111/list/">検索履歴・おすすめ</a>'
    upstream['body'] += '<script>fetch("https://foreign.invalid/write", {method:"POST"})</script>'
    if mode == 'zero':
        upstream.update(status=404, body='<div class="t-c-list-main-total">0 ～ 0件目/全0件</div>'
                        '<p>入力したキーワードに一致する作品が見つかりませんでした。</p>'
                        + card())  # An unrelated recommendation is outside the search section.
    elif mode == 'unknown':
        upstream['body'] = '<p>Unknown site layout</p>'
    elif mode == 'bad_count':
        upstream['body'] += '<div class="t-c-list-main-total">1 ～ 2件目/全2件</div>'
    elif mode == 'redirect':
        upstream['status'] = 302
    elif mode == 'server_error':
        upstream['status'] = 503
    if mode in {'ok', 'partial', 'limit', 'zero'}:
        result = await search.search_works(browser_page, title)
        assert result.complete == (mode in {'ok', 'zero'})
        assert len(result.candidates) == (0 if mode == 'zero' else 24 if mode == 'limit' else 1)
        if result.candidates:
            candidate = result.candidates[0]
            assert (candidate.author, candidate.genre, candidate.work_title) == (
                'Test Writer', 'マンガ', 'synthetic 1')
    else:
        with pytest.raises(ObservationUnavailable):
            await search.search_works(browser_page, title)
    assert upstream['requests'] == [('GET', url)]


@pytest.mark.parametrize('mode', ['ok', 'wrong_canonical', 'no_series', 'two_series', 'foreign', 'reader'])
async def test_product_series_comes_only_from_bound_breadcrumb(browser_page, upstream, mode):
    canonical = PRODUCT if mode != 'wrong_canonical' else PRODUCT.replace('000001/', '000002/')
    series = 'https://foreign.invalid/series/900/list/' if mode == 'foreign' else SERIES
    breadcrumb = '' if mode == 'no_series' else f'<a href="{series}">Synthetic Work</a>'
    if mode == 'two_series':
        breadcrumb += '<a href="https://bookwalker.jp/series/901/list/">Other</a>'
    upstream['body'] = f'<link rel="canonical" href="{canonical}"><nav class="t-c-breadcrumb">{breadcrumb}</nav>'
    upstream['body'] += '<a href="https://bookwalker.jp/series/999/list/">Recommendation</a>'
    candidate = search.WorkCandidate(PRODUCT + '?sample=1' if mode == 'reader' else PRODUCT, 'Synthetic Work')
    if mode == 'ok':
        assert await search.candidate_series_url(browser_page, candidate) == SERIES
    else:
        with pytest.raises(ObservationUnavailable):
            await search.candidate_series_url(browser_page, candidate)
    assert upstream['requests'] == ([] if mode == 'reader' else [('GET', PRODUCT)])
