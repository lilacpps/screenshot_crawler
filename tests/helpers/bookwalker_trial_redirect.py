from urllib.parse import quote

TRIAL_VIEWER_ID = '00000000-0000-4000-8000-000000000099'


def trial_redirect_proof(product_url):
    viewer = f'https://viewer.bookwalker.jp/03/30/viewer.html?cid={TRIAL_VIEWER_ID}&cty=2'
    api = (f'https://viewer.bookwalker.jp/browserWebApi/03/view?cid={TRIAL_VIEWER_ID}'
           f'&backUrl={quote(product_url, safe="")}')
    return {'product_url': product_url, 'viewer_url': viewer, 'documents': [
        {'url': product_url + '?sample=1', 'status': 302, 'location': api},
        {'url': api, 'status': 302, 'location': viewer},
        {'url': viewer, 'status': 200, 'location': None},
    ]}
